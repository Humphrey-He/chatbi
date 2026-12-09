from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.config import settings


def make_engine(database_url: str | None = None) -> Engine:
    url = database_url or settings.database_url
    if url.startswith("sqlite:"):
        if url in {"sqlite://", "sqlite:///:memory:"}:
            return create_engine(url)
        if url.startswith("sqlite:///./"):
            Path(url.removeprefix("sqlite:///./")).parent.mkdir(parents=True, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False})
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("DATABASE_URL must use SQLite or PostgreSQL via psycopg")
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5, "options": "-c statement_timeout=5000"},
    )


engine = make_engine()


def fetch_all(sql: str, params: dict | None = None) -> list[dict]:
    with engine.connect() as connection:
        result = connection.execute(text(sql), params or {})
        return [dict(row) for row in result.mappings().all()]
