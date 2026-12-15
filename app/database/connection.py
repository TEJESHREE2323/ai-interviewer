"""Database engine, session factory and schema creation."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BASE_DIR, get_settings


class Base(DeclarativeBase):
    pass


def resolve_database_url(url: str) -> str:
    """Make relative SQLite paths independent of the current directory."""
    if url.startswith("sqlite:///./"):
        relative = url.removeprefix("sqlite:///./")
        return f"sqlite:///{(BASE_DIR / relative).as_posix()}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def _make_engine(url: str):
    database_url = resolve_database_url(url)
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=not database_url.startswith("sqlite"),
        future=True,
    )


settings = get_settings()
engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def init_db(bind_engine=None) -> None:
    """Create tables. Import models first so they are registered on the metadata."""
    from app import models  # noqa: F401  (import registers the ORM models)

    target = bind_engine or engine
    Base.metadata.create_all(bind=target)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def upload_directory() -> Path:
    path = get_settings().upload_dir
    path.mkdir(parents=True, exist_ok=True)
    return path
