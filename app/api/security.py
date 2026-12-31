"""Password hashing (scrypt) and signed, expiring login tokens."""
import hashlib
import hmac
import os
import time

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from app.core import config
from app.db.models import User
from app.db.session import get_db

bearer = OAuth2PasswordBearer(tokenUrl="v1/auth/login")


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def verify(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split(":")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def make_token(user: User) -> str:
    claims = {"sub": str(user.id), "ver": user.token_version, "exp": int(time.time()) + 3600}
    return jwt.encode(claims, config.jwt_secret(), algorithm="HS256")


def current_user(token: str = Depends(bearer), db=Depends(get_db)) -> User:
    try:
        claims = jwt.decode(token, config.jwt_secret(), algorithms=["HS256"])
        user = db.get(User, int(claims["sub"]))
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
