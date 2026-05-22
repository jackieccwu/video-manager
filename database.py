from __future__ import annotations

from pathlib import Path
from sqlalchemy import Engine, create_engine, func
from sqlalchemy.orm import Session, sessionmaker
from models import Base
from config import get_config


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def init_db() -> None:
    global _engine, _SessionLocal
    cfg = get_config()
    Path(cfg.db_path).parent.mkdir(parents=True, exist_ok=True)
    _engine = create_engine(
        f"sqlite:///{cfg.db_path}", echo=False,
        connect_args={"timeout": 15, "check_same_thread": False}
    )
    _SessionLocal = sessionmaker(bind=_engine)
    Base.metadata.create_all(_engine)


def get_session() -> Session:
    if _SessionLocal is None:
        init_db()
    return _SessionLocal()


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        init_db()
    return _engine
