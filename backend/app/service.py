"""Connects mailboxes, the agent and the database: syncing, processing and decisions."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from . import oauth, rag
from .agent import build_graph
from .brain import brain_for
from .config import settings
from .db import Email, Mailbox, Session, Usage, User, now
from .mail import PROVIDERS

log = logging.getLogger("replydesk")


def make_checkpointer():
    if settings.is_postgres:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        pool = ConnectionPool(settings.database_url.replace("+psycopg", ""), min_size=0, max_size=5, open=True,
                              check=ConnectionPool.check_connection,
                              kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        saver = PostgresSaver(pool)
    else:
        import sqlite3
        from langgraph.checkpoint.sqlite import SqliteSaver
        saver = SqliteSaver(sqlite3.connect(settings.data_dir / "agent.db", check_same_thread=False))
    saver.setup()
    return saver


def _send(email_id: int, body: str) -> str:
    """Send one approved reply. Returns an error message, or '' when it was sent."""
    with Session() as db:
        email = db.get(Email, email_id)
        box = db.get(Mailbox, email.mailbox_id)
    try:
        PROVIDERS[box.provider].send(box, email, body)
        return ""
    except oauth.ReconnectNeeded:
        _mark_reconnect(box.id)
        return "Your mailbox needs to be reconnected before this can be sent."
    except httpx.HTTPStatusError as e:
        return f"The mail service refused the reply (error {e.response.status_code}). It was not sent."
    except Exception:
        log.exception("send failed for email %s", email_id)
        return "The connection dropped while sending. Check your Sent folder before trying again."


checkpointer = make_checkpointer()


def _brain(user_id: int):
    with Session() as db:  # looked up on every step, so removing someone's AI access applies at once
        return brain_for(db.get(User, user_id).email)


graph = build_graph(lambda user_id: _brain(user_id), rag.search, _send, checkpointer)


def _cfg(email_id: int) -> dict:
    return {"configurable": {"thread_id": f"email-{email_id}"}}


def _claim(email_id: int, user_id: int | None, before: tuple[str, ...], after: str) -> bool:
    """Move an email between states in one step, so two clicks or two workers can't both act on it."""
    q = update(Email).where(Email.id == email_id, Email.status.in_(before)).values(status=after)
    if user_id is not None:
        q = q.where(Email.user_id == user_id)
    with Session() as db:
        n = db.execute(q).rowcount
        db.commit()
        return n == 1


def _save_result(email_id: int) -> None:
    v = graph.get_state(_cfg(email_id)).values
    outcome = v.get("outcome")
    with Session() as db:
        e = db.get(Email, email_id)
        if not e:  # mailbox was removed meanwhile
            checkpointer.delete_thread(f"email-{email_id}")
            return
        e.status = outcome or "needs_review"
        e.category, e.summary, e.steps = v["category"], v["summary"], v["steps"]
        e.draft, e.concerns = v.get("draft", ""), v.get("concerns", [])
        e.sources = [{"title": p["title"], "text": p["text"]} for p in v.get("passages", [])]
        checked = settings.demo_mode or settings.ai_allowed(db.get(User, e.user_id).email)
        e.grounded = checked and bool(e.sources) and not e.concerns
        e.error = v.get("send_error", "")
        if outcome == "sent":
            e.sent_at = now()
        db.commit()
    if outcome:  # finished: don't keep a second copy of the email in agent storage
        checkpointer.delete_thread(f"email-{email_id}")


LIMIT_TEXT = "Today's limit for AI drafts is used up. Try again tomorrow."


def take_allowance(user_id: int) -> bool:
    """Count one AI run for this user. False when today's limit is used up."""
    limit, day = settings.daily_drafts_per_user, now().date().isoformat()
    if not limit:
        return True
    with Session() as db:
        if not db.get(Usage, (user_id, day)):
            try:
                db.add(Usage(user_id=user_id, day=day, drafts=0))
                db.commit()
            except IntegrityError:
                db.rollback()
        n = db.execute(update(Usage).where(Usage.user_id == user_id, Usage.day == day, Usage.drafts < limit)
                       .values(drafts=Usage.drafts + 1)).rowcount
        db.commit()
        return n == 1


def process(email_id: int) -> None:
    if not _claim(email_id, None, ("queued",), "processing"):
        return
    try:
        with Session() as db:
            e = db.get(Email, email_id)
            u = db.get(User, e.user_id)
        if not take_allowance(u.id):
            with Session() as db:
                db.execute(update(Email).where(Email.id == email_id).values(status="failed", error=LIMIT_TEXT))
                db.commit()
            return
        checkpointer.delete_thread(f"email-{email_id}")
        graph.invoke({
            "user_id": u.id, "email_id": e.id, "forced": e.forced,
            "email": {"from_name": e.from_name, "from_addr": e.from_addr, "subject": e.subject, "body": e.body},
            "style": {"name": u.name, "tone": u.tone, "signature": u.signature},
        }, _cfg(email_id))
        _save_result(email_id)
    except Exception:
        log.exception("processing failed for email %s", email_id)
        with Session() as db:
            db.execute(update(Email).where(Email.id == email_id).values(
                status="failed", error="The AI could not process this email. Check the AI key and model name, then try again."))
            db.commit()


def decide(email_id: int, user_id: int, action: str, body: str, feedback: str = "") -> bool:
    """Resume the paused agent with the user's decision. False if the email isn't waiting for one."""
    busy = "sending" if action == "approve" else "processing"
    if not _claim(email_id, user_id, ("needs_review",), busy):
        return False
    from langgraph.types import Command
    try:
        graph.invoke(Command(resume={"action": action, "body": body, "feedback": feedback}), _cfg(email_id))
        _save_result(email_id)
    except Exception:
        log.exception("decision failed for email %s", email_id)
        # Start over from the email rather than leave the agent half-way.
        with Session() as db:
            db.execute(update(Email).where(Email.id == email_id).values(
                status="failed", draft=body, error="Something went wrong. If you approved this reply, check your Sent folder before trying again."))
            db.commit()
    return True


def _mark_reconnect(mailbox_id: int) -> None:
    with Session() as db:
        db.execute(update(Mailbox).where(Mailbox.id == mailbox_id).values(
            status="reconnect", error="Permission expired or was removed. Connect this mailbox again."))
        db.commit()


_sync_locks: dict[int, threading.Lock] = {}


def sync(mailbox_id: int) -> None:
    lock = _sync_locks.setdefault(mailbox_id, threading.Lock())
    if not lock.acquire(blocking=False):
        return
    try:
        with Session() as db:
            box = db.get(Mailbox, mailbox_id)
            if not box or box.status != "active":
                return
            known = set(db.scalars(select(Email.provider_id).where(Email.mailbox_id == box.id)))
        try:
            items = PROVIDERS[box.provider].fetch(box, known)
        except oauth.ReconnectNeeded:
            return _mark_reconnect(mailbox_id)
        except Exception as ex:
            log.warning("sync failed for mailbox %s: %s", mailbox_id, type(ex).__name__)
            with Session() as db:
                db.execute(update(Mailbox).where(Mailbox.id == mailbox_id).values(error="Last check failed. It will retry automatically."))
                db.commit()
            return
        for item in items:
            automated = item.pop("automated")
            if not item["from_addr"] or item["from_addr"] == box.address:
                continue
            if automated:
                item |= {"status": "skipped", "category": "automated", "summary": automated, "steps": [f"Skipped: {automated.lower()}"]}
            with Session() as db:
                try:
                    db.add(Email(user_id=box.user_id, mailbox_id=box.id, **item))
                    db.commit()
                except IntegrityError:
                    pass
        with Session() as db:
            db.execute(update(Mailbox).where(Mailbox.id == mailbox_id).values(last_synced_at=now(), error=""))
            db.commit()
    finally:
        lock.release()


class Worker:
    """Checks every mailbox on a timer and drafts replies. Run exactly one per deployment."""

    def __init__(self):
        self.wake, self.stopping = threading.Event(), False
        self.pool = ThreadPoolExecutor(settings.worker_threads)
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        with Session() as db:  # recover from a restart in the middle of work
            db.execute(update(Email).where(Email.status == "processing").values(status="queued"))
            db.execute(update(Email).where(Email.status == "sending").values(
                status="failed", error="The app restarted while sending. Check your Sent folder before trying again."))
            db.commit()
        self.thread.start()

    def run_once(self):
        with Session() as db:
            boxes = list(db.scalars(select(Mailbox.id).where(Mailbox.status == "active")))
        list(self.pool.map(sync, boxes))
        with Session() as db:
            queued = list(db.scalars(select(Email.id).where(Email.status == "queued").order_by(Email.received_at.desc())))
        list(self.pool.map(process, queued))

    def _loop(self):
        while not self.stopping:
            self.wake.clear()
            try:
                self.run_once()
            except Exception:
                log.exception("worker round failed")
            self.wake.wait(settings.poll_seconds)

    def stop(self):
        self.stopping = True
        self.wake.set()
        self.pool.shutdown(cancel_futures=True)
        if settings.is_postgres:
            checkpointer.conn.close()


worker = Worker()
