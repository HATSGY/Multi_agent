from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True,
                       hide_parameters=True)  # keep row values out of error logs
Session = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with Session() as db:
        yield db
