"""OAuth for Google (sign-in + Gmail) and Microsoft (Outlook), using the code flow with PKCE."""
import base64
import hashlib
import secrets
import threading
import time
from urllib.parse import urlencode

import httpx

from .config import settings
from .db import Mailbox, Session
from .security import decrypt, encrypt

http = httpx.Client(timeout=30)

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send"]


class OAuthError(Exception):
    """Something the user should see."""


class ReconnectNeeded(Exception):
    """The mailbox permission expired or was withdrawn."""


def provider(name: str) -> dict:
    if name == "google":
        return {
            "auth": "https://accounts.google.com/o/oauth2/v2/auth",
            "token": "https://oauth2.googleapis.com/token",
            "id": settings.google_client_id,
            "secret": settings.google_client_secret,
            "scope": " ".join(["openid", "email", "profile", *GMAIL_SCOPES]),
            "extra": {"access_type": "offline", "prompt": "consent"},
        }
    base = f"https://login.microsoftonline.com/{settings.microsoft_tenant}/oauth2/v2.0"
    return {
        "auth": f"{base}/authorize",
        "token": f"{base}/token",
        "id": settings.microsoft_client_id,
        "secret": settings.microsoft_client_secret,
        "scope": "openid email offline_access User.Read Mail.Read Mail.Send",
        "extra": {"prompt": "select_account"},
    }


def redirect_uri(name: str) -> str:
    return f"{settings.public_url}/auth/{name}/callback"


def start(name: str, session: dict) -> str:
    p = provider(name)
    if not p["id"]:
        raise OAuthError(f"{name.title()} sign-in isn't set up yet. Add its client ID and secret to .env.")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    session["oauth"] = {"name": name, "state": state, "verifier": verifier}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return p["auth"] + "?" + urlencode({
        "client_id": p["id"], "redirect_uri": redirect_uri(name), "response_type": "code",
        "scope": p["scope"], "state": state, "code_challenge": challenge,
        "code_challenge_method": "S256", **p["extra"],
    })


def finish(name: str, session: dict, code: str, state: str) -> dict:
    saved = session.pop("oauth", None)
    if not saved or saved["name"] != name or not secrets.compare_digest(saved["state"], state):
        raise OAuthError("That sign-in link expired. Please try again.")
    p = provider(name)
    r = http.post(p["token"], data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(name),
        "client_id": p["id"], "client_secret": p["secret"], "code_verifier": saved["verifier"],
    })
    if r.status_code != 200:
        raise OAuthError(f"{name.title()} did not complete the sign-in. Please try again.")
    data = r.json()
    if name == "google" and not set(GMAIL_SCOPES) <= set(data.get("scope", "").split()):
        raise OAuthError("Please tick both Gmail boxes on Google's screen, so the app can read emails and send approved replies.")
    if not data.get("refresh_token"):
        raise OAuthError("No long-term permission was given. Remove the app from your account's connected apps, then try again.")
    return _tokens(data)


def _tokens(data: dict, old_refresh: str = "") -> dict:
    return {
        "access": data["access_token"],
        "refresh": data.get("refresh_token") or old_refresh,
        "expires": time.time() + int(data.get("expires_in", 3600)) - 120,
    }


def google_profile(tokens: dict) -> dict:
    r = http.get("https://openidconnect.googleapis.com/v1/userinfo", headers=bearer(tokens["access"]))
    r.raise_for_status()
    return r.json()


def microsoft_address(tokens: dict) -> str:
    r = http.get("https://graph.microsoft.com/v1.0/me", headers=bearer(tokens["access"]))
    r.raise_for_status()
    me = r.json()
    return (me.get("mail") or me["userPrincipalName"]).lower()


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


_refresh_lock = threading.Lock()


def access_token(mailbox_id: int) -> str:
    """Return a valid access token, refreshing and saving it when it has expired."""
    with _refresh_lock, Session() as db:
        box = db.get(Mailbox, mailbox_id)
        tokens = decrypt(box.tokens)
        if tokens["expires"] > time.time():
            return tokens["access"]
        p = provider("google" if box.provider == "gmail" else "microsoft")
        r = http.post(p["token"], data={
            "grant_type": "refresh_token", "refresh_token": tokens["refresh"],
            "client_id": p["id"], "client_secret": p["secret"],
        })
        if r.status_code in (400, 401) and r.json().get("error") in ("invalid_grant", "interaction_required"):
            raise ReconnectNeeded
        r.raise_for_status()
        tokens = _tokens(r.json(), tokens["refresh"])
        box.tokens = encrypt(tokens)
        db.commit()
        return tokens["access"]


def revoke(box: Mailbox) -> None:
    """Best effort. Microsoft has no equivalent call, so we only delete our copy."""
    if box.provider == "gmail" and box.tokens:
        try:
            http.post("https://oauth2.googleapis.com/revoke", data={"token": decrypt(box.tokens)["refresh"]})
        except Exception:
            pass
