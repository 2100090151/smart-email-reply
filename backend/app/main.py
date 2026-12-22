"""Web server: sign-in, the JSON API and the built web app."""
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from starlette.middleware.sessions import SessionMiddleware

from . import demo, oauth, privacy, rag, service
from .config import ROOT, settings
from .db import Chunk, Document, Email, Mailbox, Session, User, create_tables
from .security import encrypt

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs can hold search terms


@asynccontextmanager
async def lifespan(_):
    create_tables()
    if settings.run_worker:
        service.worker.start()
    yield
    service.worker.stop()


app = FastAPI(title="ReplyDesk", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, same_site="lax",
                   https_only=settings.public_url.startswith("https"), max_age=14 * 86400)


def current_user(request: Request) -> User:
    with Session() as db:
        user = db.get(User, request.session.get("user_id") or 0)
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


# ---------- sign-in ----------

def _upsert_user(sub: str, email: str, name: str) -> int:
    with Session() as db:
        user = db.scalar(select(User).where(User.google_sub == sub))
        if not user:
            user = User(google_sub=sub, email=email, name=name, signature=f"Regards,\n{name}")
            db.add(user)
        user.email = email
        db.commit()
        return user.id


def _connect(user_id: int, provider: str, address: str, tokens: dict | None) -> None:
    with Session() as db:
        box = db.scalar(select(Mailbox).where(Mailbox.user_id == user_id, Mailbox.provider == provider, Mailbox.address == address))
        if not box:
            box = Mailbox(user_id=user_id, provider=provider, address=address)
            db.add(box)
        box.tokens, box.status, box.error = encrypt(tokens) if tokens else "", "active", ""
        db.commit()
    service.worker.wake.set()


@app.get("/auth/{name}/start")
def auth_start(name: str, request: Request):
    if name not in ("google", "microsoft"):
        raise HTTPException(404)
    if name == "microsoft":
        current_user(request)  # Outlook is added to an existing account
    try:
        return RedirectResponse(oauth.start(name, request.session))
    except oauth.OAuthError as e:
        return RedirectResponse(f"/?error={quote(str(e))}")


@app.get("/auth/{name}/callback")
def auth_callback(name: str, request: Request, code: str = "", state: str = ""):
    if name not in ("google", "microsoft"):
        raise HTTPException(404)
    if not code:
        return RedirectResponse(f"/?error={quote('Sign-in was cancelled.')}")
    try:
        tokens = oauth.finish(name, request.session, code, state)
        if name == "google":
            profile = oauth.google_profile(tokens)
            user_id = request.session.get("user_id")
            if not user_id:  # signing in; otherwise a signed-in user is adding another Gmail
                user_id = _upsert_user(profile["sub"], profile["email"].lower(), profile.get("name") or profile["email"])
                request.session.clear()
                request.session["user_id"] = user_id
            _connect(user_id, "gmail", profile["email"].lower(), tokens)
        else:
            _connect(current_user(request).id, "outlook", oauth.microsoft_address(tokens), tokens)
    except oauth.OAuthError as e:
        return RedirectResponse(f"/?error={quote(str(e))}")
    return RedirectResponse("/")


@app.post("/auth/demo")
def auth_demo(request: Request):
    if not settings.demo_mode:
        raise HTTPException(404)
    user_id = _upsert_user("demo", "demo@example.com", "Demo User")
    with Session() as db:
        has_docs = db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user_id))
    if not has_docs:
        rag.add_document(user_id, demo.DOCUMENT_TITLE, demo.DOCUMENT)
    request.session["user_id"] = user_id
    _connect(user_id, "demo", "demo@example.com", None)
    return {"ok": True}


@app.post("/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


# ---------- API ----------

@app.get("/privacy", response_class=HTMLResponse)
def privacy_page():
    return privacy.page()


@app.get("/health")
def health():
    # No database query: a pinger calls this often, and a free database must be able to sleep.
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"demo": settings.demo_mode, "google": bool(settings.google_client_id),
            "microsoft": bool(settings.microsoft_client_id), "ai": bool(settings.llm_model)}


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    with Session() as db:
        boxes = db.scalars(select(Mailbox).where(Mailbox.user_id == user.id).order_by(Mailbox.id)).all()
        documents = db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user.id))
    return {"documents": documents, "email": user.email, "name": user.name, "tone": user.tone, "signature": user.signature, "ai": settings.ai_allowed(user.email), "rewrite": settings.demo_mode or settings.ai_allowed(user.email),
            "mailboxes": [{"id": b.id, "provider": b.provider, "address": b.address, "status": b.status,
                           "error": b.error, "last_synced_at": b.last_synced_at} for b in boxes]}


class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    tone: str = Field(max_length=500)
    signature: str = Field(max_length=2000)


@app.put("/api/me")
def update_me(data: StyleIn, user: User = Depends(current_user)):
    with Session() as db:
        u = db.get(User, user.id)
        u.name, u.tone, u.signature = data.name, data.tone, data.signature
        db.commit()
    return {"ok": True}


def _delete_mailboxes(user_id: int, box_id: int | None = None) -> int:
    with Session() as db:
        q = select(Mailbox).where(Mailbox.user_id == user_id)
        boxes = db.scalars(q.where(Mailbox.id == box_id) if box_id else q).all()
        for box in boxes:
            for eid in db.scalars(select(Email.id).where(Email.mailbox_id == box.id)):
                service.checkpointer.delete_thread(f"email-{eid}")
            shared = db.scalar(select(func.count()).select_from(Mailbox).where(
                Mailbox.provider == box.provider, Mailbox.address == box.address, Mailbox.id != box.id))
            if not shared:  # revoking would cut off another account using the same Gmail
                oauth.revoke(box)
            db.delete(box)
        db.commit()
        return len(boxes)


@app.delete("/api/me")
def delete_account(request: Request, user: User = Depends(current_user)):
    _delete_mailboxes(user.id)
    with Session() as db:
        db.execute(delete(User).where(User.id == user.id))
        db.commit()
    request.session.clear()
    return {"ok": True}


@app.delete("/api/mailboxes/{box_id}")
def disconnect(box_id: int, user: User = Depends(current_user)):
    if not _delete_mailboxes(user.id, box_id):
        raise HTTPException(404)
    return {"ok": True}


@app.post("/api/sync")
def sync_now(user: User = Depends(current_user)):
    service.worker.wake.set()
    return {"ok": True}


VIEWS = {"review": ("needs_review", "queued", "processing", "sending", "failed"),
         "sent": ("sent",), "skipped": ("skipped",), "discarded": ("discarded",)}


@app.get("/api/emails")
def list_emails(view: str = "review", user: User = Depends(current_user)):
    if view not in VIEWS:
        raise HTTPException(404)
    with Session() as db:
        counts = dict(db.execute(select(Email.status, func.count()).where(Email.user_id == user.id).group_by(Email.status)).all())
        rows = db.scalars(select(Email).where(Email.user_id == user.id, Email.status.in_(VIEWS[view]))
                          .order_by(Email.received_at.desc()).limit(200)).all()
    return {"counts": {k: sum(counts.get(s, 0) for s in v) for k, v in VIEWS.items()},
            "emails": [{"id": e.id, "from_name": e.from_name, "from_addr": e.from_addr, "subject": e.subject, "status": e.status,
                        "category": e.category, "summary": e.summary, "grounded": e.grounded, "received_at": e.received_at} for e in rows]}


def _own(db, email_id: int, user: User) -> Email:
    e = db.scalar(select(Email).where(Email.id == email_id, Email.user_id == user.id))
    if not e:
        raise HTTPException(404, "Email not found.")
    return e


@app.get("/api/emails/{email_id}")
def get_email(email_id: int, user: User = Depends(current_user)):
    with Session() as db:
        e = _own(db, email_id, user)
        box = db.get(Mailbox, e.mailbox_id)
    fields = ("id", "from_name", "from_addr", "reply_to", "subject", "body", "received_at", "status", "category", "summary",
              "draft", "grounded", "concerns", "sources", "steps", "error", "sent_at")
    return {f: getattr(e, f) for f in fields} | {"mailbox": box.address}


class ApproveIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000, pattern=r"\S")


class ReviseIn(ApproveIn):
    feedback: str = Field(min_length=1, max_length=2000, pattern=r"\S")


def _decide(email_id: int, user: User, action: str, body: str = "", feedback: str = ""):
    if not service.decide(email_id, user.id, action, body, feedback):
        raise HTTPException(409, "This email isn't waiting for your review any more.")
    return get_email(email_id, user)


@app.post("/api/emails/{email_id}/approve")
def approve(email_id: int, data: ApproveIn, user: User = Depends(current_user)):
    return _decide(email_id, user, "approve", data.body)


@app.post("/api/emails/{email_id}/revise")
def revise(email_id: int, data: ReviseIn, user: User = Depends(current_user)):
    if not (settings.demo_mode or settings.ai_allowed(user.email)):
        raise HTTPException(400, "Rewriting isn't available for this account. You can edit the reply yourself.")
    if not service.take_allowance(user.id):
        raise HTTPException(429, service.LIMIT_TEXT)
    return _decide(email_id, user, "revise", data.body, data.feedback)


@app.post("/api/emails/{email_id}/discard")
def discard(email_id: int, user: User = Depends(current_user)):
    return _decide(email_id, user, "discard")


@app.post("/api/emails/{email_id}/redo")
def redo(email_id: int, user: User = Depends(current_user)):
    """Write a new draft for an email that was skipped, discarded or failed."""
    with Session() as db:
        e = _own(db, email_id, user)
        if e.status not in ("skipped", "discarded", "failed"):
            raise HTTPException(409, "This email can't be redone.")
        e.status, e.forced, e.error = "queued", True, ""
        db.commit()
    service.worker.wake.set()
    return {"ok": True}


@app.get("/api/documents")
def documents(user: User = Depends(current_user)):
    with Session() as db:
        rows = db.execute(select(Document, func.count(Chunk.id)).outerjoin(Chunk, Chunk.document_id == Document.id)
                          .where(Document.user_id == user.id).group_by(Document.id).order_by(Document.id.desc())).all()
        return [{"id": d.id, "title": d.title, "created_at": d.created_at, "passages": n} for d, n in rows]


@app.get("/api/documents/{doc_id}")
def read_document(doc_id: int, user: User = Depends(current_user)):
    with Session() as db:
        parts = db.scalars(select(Chunk.text).where(Chunk.document_id == doc_id, Chunk.user_id == user.id).order_by(Chunk.id)).all()
    if not parts:
        raise HTTPException(404, "Document not found.")
    return {"text": "\n\n".join(parts)}


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=200000)


def _add(user: User, title: str, text: str):
    try:
        return {"id": rag.add_document(user.id, title, text)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/documents/note")
def add_note(data: NoteIn, user: User = Depends(current_user)):
    return _add(user, data.title, data.text)


@app.post("/api/documents/file")
def add_file(file: UploadFile, user: User = Depends(current_user)):
    data = file.file.read(10_000_001)
    if len(data) > 10_000_000:
        raise HTTPException(413, "Files can be up to 10 MB.")
    try:
        text = rag.read_file(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "This file couldn't be read. It may be damaged or password-protected.")
    return _add(user, file.filename, text)


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int, user: User = Depends(current_user)):
    with Session() as db:
        n = db.execute(delete(Document).where(Document.id == doc_id, Document.user_id == user.id)).rowcount
        db.commit()
    if not n:
        raise HTTPException(404)
    return {"ok": True}


# ---------- web app ----------

DIST: Path = ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/")
    def index():
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
