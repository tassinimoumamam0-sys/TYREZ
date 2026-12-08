from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import get, data_dir

Base = declarative_base()

_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        url = get("app.db_url", "sqlite:///./data/autostudio.db")
        if url.startswith("sqlite"):
            Path("./data").mkdir(exist_ok=True)
        _engine = create_engine(url, connect_args={"check_same_thread": False} if "sqlite" in url else {})
    return _engine


def get_session():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=get_engine())
    return _SessionLocal()


def init_db():
    from app.db import models  # noqa
    Base.metadata.create_all(bind=get_engine())
    data_dir()
