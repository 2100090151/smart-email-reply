"""Mail providers. Each one has fetch() and send(); adding a provider means adding one class."""
import base64
import re
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import getaddresses
from html.parser import HTMLParser

from . import oauth
from .config import settings
from .db import Email, Mailbox

MAX_BODY = 12000


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "title"):
            self.skip += 1
        elif tag in ("br", "p", "div", "tr", "li"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "title"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    return re.sub(r"\n\s*\n+", "\n\n", "".join(p.out)).strip()


def is_automated(from_addr: str, headers: dict) -> str:
    """Reason to never reply, or ''. Stops reply loops with bots, and skips mailing lists."""
    if re.match(r"(no-?reply|do-?not-?reply|mailer-daemon|postmaster|bounces?|notifications?)\b", from_addr, re.I):
        return "Sent from a no-reply address"
    if headers.get("auto-submitted", "no").lower() != "no":
        return "Automatic message"
    if "list-unsubscribe" in headers or "list-id" in headers or headers.get("precedence", "").lower() in ("bulk", "list", "junk"):
        return "Newsletter or mailing list"
    return ""


def _address(value: str) -> tuple[str, str]:
    found = getaddresses([value or ""])
    return (found[0][0], found[0][1].lower()) if found else ("", "")


def _raise(r):
    if r.status_code == 401:
        raise oauth.ReconnectNeeded
    r.raise_for_status()
    return r


class Gmail:
    base = "https://gmail.googleapis.com/gmail/v1/users/me"

    def fetch(self, box: Mailbox, known: set[str]) -> list[dict]:
        h = oauth.bearer(oauth.access_token(box.id))
        listing = _raise(oauth.http.get(f"{self.base}/messages", headers=h, params={
            "q": f"in:inbox is:unread newer_than:{settings.lookback_days}d -category:promotions -category:social",
            "maxResults": settings.max_emails_per_sync,
        })).json()
        ids = [m["id"] for m in listing.get("messages", []) if m["id"] not in known]
        return [self._parse(_raise(oauth.http.get(f"{self.base}/messages/{i}", headers=h, params={"format": "full"})).json()) for i in ids]

    def _parse(self, m: dict) -> dict:
        headers = {x["name"].lower(): x["value"] for x in m["payload"].get("headers", [])}
        name, addr = _address(headers.get("from", ""))
        return {
            "provider_id": m["id"], "thread_id": m["threadId"],
            "message_id": headers.get("message-id", ""), "references": headers.get("references", ""),
            "from_name": name, "from_addr": addr,
            "reply_to": _address(headers.get("reply-to", ""))[1] or addr,
            "subject": headers.get("subject", ""), "body": self._body(m["payload"])[:MAX_BODY],
            "received_at": datetime.fromtimestamp(int(m["internalDate"]) / 1000, timezone.utc),
            "automated": is_automated(addr, headers),
        }

    def _body(self, payload: dict) -> str:
        found = {}

        def walk(part):
            data = part.get("body", {}).get("data")
            if data and not part.get("filename"):
                raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
                found.setdefault(part.get("mimeType"), raw)
            for child in part.get("parts", []):
                walk(child)

        walk(payload)
        return found["text/plain"].strip() if found.get("text/plain", "").strip() else html_to_text(found.get("text/html", ""))

    def send(self, box: Mailbox, email: Email, body: str) -> None:
        msg = EmailMessage()
        msg["To"], msg["From"] = email.reply_to, box.address
        subject = " ".join(email.subject.split())
        msg["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        if email.message_id:
            msg["In-Reply-To"] = email.message_id.strip()
            msg["References"] = " ".join(f"{email.references} {email.message_id}".split())
        msg.set_content(body)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        _raise(oauth.http.post(f"{self.base}/messages/send", json={"raw": raw, "threadId": email.thread_id},
                               headers=oauth.bearer(oauth.access_token(box.id))))


class Outlook:
    base = "https://graph.microsoft.com/v1.0/me"

    def _headers(self, box):
        return oauth.bearer(oauth.access_token(box.id)) | {"Prefer": 'IdType="ImmutableId", outlook.body-content-type="text"'}

    def fetch(self, box: Mailbox, known: set[str]) -> list[dict]:
        since = (datetime.now(timezone.utc) - timedelta(days=settings.lookback_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        data = _raise(oauth.http.get(f"{self.base}/mailFolders/inbox/messages", headers=self._headers(box), params={
            "$filter": f"receivedDateTime ge {since} and isRead eq false",
            "$orderby": "receivedDateTime desc", "$top": settings.max_emails_per_sync,
            "$select": "id,conversationId,internetMessageId,from,replyTo,subject,body,receivedDateTime,internetMessageHeaders",
        })).json()
        return [self._parse(m) for m in data["value"] if m["id"] not in known and m.get("from")]

    def _parse(self, m: dict) -> dict:
        sender = m["from"]["emailAddress"]
        addr = sender.get("address", "").lower()
        reply = m.get("replyTo") or []
        body = m["body"]["content"]
        headers = {x["name"].lower(): x["value"] for x in m.get("internetMessageHeaders") or []}
        return {
            "provider_id": m["id"], "thread_id": m.get("conversationId", ""),
            "message_id": m.get("internetMessageId", ""), "references": "",
            "from_name": sender.get("name", ""), "from_addr": addr,
            "reply_to": reply[0]["emailAddress"]["address"].lower() if reply else addr,
            "subject": m.get("subject") or "",
            "body": (html_to_text(body) if m["body"]["contentType"] == "html" else body.strip())[:MAX_BODY],
            "received_at": datetime.fromisoformat(m["receivedDateTime"].replace("Z", "+00:00")),
            "automated": is_automated(addr, headers),
        }

    def send(self, box: Mailbox, email: Email, body: str) -> None:
        # Graph's reply action keeps the conversation threading for us.
        _raise(oauth.http.post(f"{self.base}/messages/{email.provider_id}/reply", headers=self._headers(box), json={
            "message": {
                "toRecipients": [{"emailAddress": {"address": email.reply_to}}],
                "body": {"contentType": "Text", "content": body},
            }}))


class Demo:
    """Sample inbox. Nothing leaves the computer."""

    def fetch(self, box: Mailbox, known: set[str]) -> list[dict]:
        from .demo import EMAILS
        out = []
        for i, (name, addr, subject, body, hours, automated) in enumerate(EMAILS):
            if f"demo-{i}" not in known:
                out.append({
                    "provider_id": f"demo-{i}", "thread_id": f"demo-{i}", "message_id": "", "references": "",
                    "from_name": name, "from_addr": addr, "reply_to": addr, "subject": subject, "body": body,
                    "received_at": datetime.now(timezone.utc) - timedelta(hours=hours), "automated": automated,
                })
        return out

    def send(self, box: Mailbox, email: Email, body: str) -> None:
        return None


PROVIDERS = {"gmail": Gmail(), "outlook": Outlook(), "demo": Demo()}
