"""Creates an organisation and its first admin while registration is closed.

    python -m app.create_admin <username>        (asks for the password)
"""
import getpass
import os
import sys

from app.api.accounts import NewUser, create_organisation
from app.db.session import get_db


def create(db, username: str, password: str):
    create_organisation(db, NewUser(username=username, password=password))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.create_admin <username>")
    session = get_db()
    create(next(session), sys.argv[1],
           os.getenv("ADMIN_PASSWORD") or getpass.getpass("Password: "))
    session.close()
    print("Admin created.")
