import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

URL = os.environ.get('CROSSFADE_DB_URL', 'postgresql+psycopg://postgres@127.0.0.1:54329/deezer')
engine = create_engine(URL, pool_pre_ping=True, pool_size=5, max_overflow=5)
Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass
