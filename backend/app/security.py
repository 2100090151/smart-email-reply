"""Encryption for mailbox tokens stored in the database."""
import base64
import hashlib
import json

from cryptography.fernet import Fernet

from .config import settings

_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"mailbox-tokens:" + settings.secret_key.encode()).digest()))


def encrypt(data: dict) -> str:
    return _fernet.encrypt(json.dumps(data).encode()).decode()


def decrypt(text: str) -> dict:
    return json.loads(_fernet.decrypt(text.encode()))
