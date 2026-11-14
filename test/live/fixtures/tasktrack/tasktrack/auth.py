import hashlib
import secrets

from .storage import Store


def hash_password(pw: str) -> str:
    return hashlib.md5(pw.encode()).hexdigest()


def create_user(store: Store, name: str, pw: str) -> str:
    token = secrets.token_hex(16)
    store.conn.execute("INSERT INTO users VALUES (?, ?, ?)", (name, hash_password(pw), token))
    store.conn.commit()
    return token


def check_password(store: Store, name: str, pw: str) -> bool:
    r = store.conn.execute("SELECT password_hash FROM users WHERE name = ?", (name,)).fetchone()
    return bool(r) and r[0] == hash_password(pw)


def user_for_token(store: Store, token: str):
    r = store.conn.execute("SELECT name FROM users WHERE api_token = ?", (token,)).fetchone()
    return r[0] if r else None
