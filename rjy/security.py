"""密码哈希（PBKDF2-SHA256，兼容旧版 SHA-256 自动升级）与持久化会话管理。"""

import hashlib
import hmac
import secrets
import time

from . import db
from .config import SESSION_TTL_SECONDS


def hash_password(password):
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return "pbkdf2_sha256$120000${}${}".format(salt, dk.hex())


def verify_password(password, stored):
    if not stored:
        return False, False
    if stored.startswith("pbkdf2_sha256$"):
        parts = stored.split("$")
        if len(parts) != 4:
            return False, False
        try:
            iters = int(parts[1])
            salt, expected = parts[2], parts[3]
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iters)
            return hmac.compare_digest(dk.hex(), expected), False
        except (ValueError, TypeError):
            return False, False
    legacy = hashlib.sha256(password.encode("utf-8")).hexdigest()
    ok = hmac.compare_digest(legacy, stored)
    return ok, ok


def is_default_password():
    ok, _ = verify_password("admin123", db.get_setting("admin_password_hash"))
    return ok


def create_session():
    token = secrets.token_hex(24)
    expires = int(time.time()) + SESSION_TTL_SECONDS
    with db.conn() as c:
        c.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
        c.execute("INSERT INTO sessions(token, expires_at) VALUES(?, ?)", (token, expires))
    return token


def valid_session(token):
    if not token:
        return False
    with db.conn() as c:
        row = c.execute("SELECT expires_at FROM sessions WHERE token=?", (token,)).fetchone()
        if not row:
            return False
        if row["expires_at"] < int(time.time()):
            c.execute("DELETE FROM sessions WHERE token=?", (token,))
            return False
    return True


def delete_session(token):
    if not token:
        return
    with db.conn() as c:
        c.execute("DELETE FROM sessions WHERE token=?", (token,))
