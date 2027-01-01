"""Optional encryption of uploads and reports in the database (DATA_ENCRYPTION_KEY)."""
import json

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import JSON, Text
from sqlalchemy.types import TypeDecorator

from app.analysis import DataError
from app.core import config

MARK = b"enc1:"  # files stored before encryption was switched on have no mark


def cipher() -> Fernet | None:
    key = config.data_key()
    if not key:
        return None
    try:
        return Fernet(key)
    except ValueError:
        raise RuntimeError("DATA_ENCRYPTION_KEY is not a valid Fernet key") from None


def seal(content: bytes) -> bytes:
    box = cipher()
    return MARK + box.encrypt(content) if box else content


def unseal(stored: bytes) -> bytes:
    if not stored.startswith(MARK):
        return stored
    box = cipher()
    if not box:
        raise DataError("This file is encrypted and DATA_ENCRYPTION_KEY is not set")
    try:
        return box.decrypt(stored[len(MARK):])
    except InvalidToken:
        raise DataError("This file cannot be decrypted with the current key") from None


JSON_MARK, TEXT_MARK = "__enc1__", "enc1:"


class SealedJSON(TypeDecorator):
    """A JSON column stored as one encrypted value when a key is set."""
    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or not cipher():
            return value
        return {JSON_MARK: seal(json.dumps(value).encode()).decode()}

    def process_result_value(self, value, dialect):
        if isinstance(value, dict) and set(value) == {JSON_MARK}:
            return json.loads(unseal(value[JSON_MARK].encode()))
        return value


class SealedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return seal(value.encode()).decode() if value and cipher() else value

    def process_result_value(self, value, dialect):
        if value and value.startswith(TEXT_MARK):
            return unseal(value.encode()).decode()
        return value
