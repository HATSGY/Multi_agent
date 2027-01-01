"""Password hashing (Argon2id) and signed, expiring login tokens."""
import hashlib
import hmac
import time

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer

from app.core import config
from app.db.models import User
from app.db.session import get_db

bearer = OAuth2PasswordBearer(tokenUrl="v1/auth/login", auto_error=False)


hasher = PasswordHasher()  # Argon2id


def hash_password(password: str) -> str:
    return hasher.hash(password)


def scrypt_hash(password: str, salt: bytes) -> str:
    """The earlier format, kept so existing accounts can still sign in."""
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def verify(password: str, stored: str) -> bool:
    try:
        if stored.startswith("$argon2"):
            return hasher.verify(stored, password)
        salt = bytes.fromhex(stored.split(":")[0])
    except (Argon2Error, InvalidHashError, ValueError):
        return False
    return hmac.compare_digest(scrypt_hash(password, salt), stored)


def outdated(stored: str) -> bool:
    return not stored.startswith("$argon2") or hasher.check_needs_rehash(stored)


def make_token(user: User) -> str:
    claims = {"sub": str(user.id), "ver": user.token_version, "exp": int(time.time()) + 3600}
    return jwt.encode(claims, config.jwt_secret(), algorithm="HS256")


def csrf_token(token: str) -> str:
    return hmac.new(config.jwt_secret().encode(), f"csrf:{token}".encode(), "sha256").hexdigest()


def current_user(request: Request, token: str | None = Depends(bearer),
                 db=Depends(get_db)) -> User:
    if not token and (token := request.cookies.get("session")):
        # a browser sends the cookie by itself, so changes also need a header it cannot forge
        sent = request.headers.get("x-csrf-token", "").encode()
        if request.method not in ("GET", "HEAD", "OPTIONS") and not hmac.compare_digest(
                sent, csrf_token(token).encode()):
            raise HTTPException(403, "Missing or wrong CSRF token")
    if not token:
        raise HTTPException(401, "Not authenticated")
    try:
        claims = jwt.decode(token, config.jwt_secret(), algorithms=["HS256"],
                            options={"require": ["exp", "sub"]})
        user_id = int(claims["sub"])
        user = db.get(User, user_id) if 0 < user_id < 2**31 else None
        # read on every call, so a removed account or changed password applies at once
        if user and (not user.active or user.token_version != claims.get("ver", 0)):
            user = None
    except (jwt.InvalidTokenError, KeyError, ValueError):
        user = None
    if not user:
        raise HTTPException(401, "Invalid or expired token")
    return user


ROLES = ("viewer", "analyst", "admin")  # each role includes the ones before it


def require(role: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in ROLES or ROLES.index(user.role) < ROLES.index(role):
            raise HTTPException(403, f"This needs the {role} role")
        return user
    return check
