"""Optional encryption of uploaded files in the database (DATA_ENCRYPTION_KEY)."""
from cryptography.fernet import Fernet, InvalidToken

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
