"""Encrypts rows saved before DATA_ENCRYPTION_KEY was set. Back up the database first.

    python -m app.encrypt_existing
"""
from sqlalchemy import select
from sqlalchemy.orm import undefer
from sqlalchemy.orm.attributes import flag_modified

from app.db.models import AgentStep, Dataset, RecommendationRecord, ResearchSource, Run
from app.db.session import get_db
from app.services.crypto import MARK, cipher, seal

FIELDS = ((Run, ("request", "result")), (AgentStep, ("detail",)),
          (ResearchSource, ("url", "title", "domain", "relevance")),
          (RecommendationRecord, ("detail",)))


def encrypt(db):
    """All or nothing, and safe to run again."""
    if not cipher():
        raise RuntimeError("Set DATA_ENCRYPTION_KEY first")
    for model, fields in FIELDS:
        for row in db.scalars(select(model)):
            for field in fields:
                flag_modified(row, field)  # saving it again encrypts it
        db.flush()
    for data in db.scalars(select(Dataset).options(undefer(Dataset.content))):
        if not data.content.startswith(MARK):
            data.content = seal(data.content)
    db.commit()


if __name__ == "__main__":
    session = get_db()
    encrypt(next(session))
    session.close()
    print("Existing rows are encrypted.")
