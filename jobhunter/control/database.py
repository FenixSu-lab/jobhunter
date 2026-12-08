from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote_plus

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

BASE_DIR = Path(__file__).resolve().parents[2]


def _load_local_env() -> None:
    path = BASE_DIR / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and (key not in os.environ or not os.environ.get(key)):
            os.environ[key] = value


_load_local_env()


def get_data_dir() -> Path:
    return Path(os.environ.get("JOBHUNTER_DATA_DIR", BASE_DIR / "data"))


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_session_factory: sessionmaker | None = None


def database_url() -> str:
    explicit = os.environ.get("JOBHUNTER_DATABASE_URL", "").strip()
    if explicit:
        return explicit
    host = os.environ.get("DATABASE_HOST", "127.0.0.1")
    port = int(os.environ.get("DATABASE_PORT", "3306"))
    user = quote_plus(os.environ.get("DATABASE_USER", "root"))
    password_value = os.environ.get("DATABASE_PASSWORD", "")
    if not password_value:
        raise RuntimeError(
            "DATABASE_PASSWORD 未设置。请复制 .env.example 为 .env，"
            "填入数据库连接信息后再运行。"
        )
    password = quote_plus(password_value)
    database = quote_plus(os.environ.get("DATABASE_NAME", "personal_use"))
    return (
        f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"
        "?charset=utf8mb4"
    )


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        url = database_url()
        kwargs: dict = {"pool_pre_ping": True, "future": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url:
                kwargs["poolclass"] = StaticPool
        _engine = create_engine(url, **kwargs)
    return _engine


def get_session_factory() -> sessionmaker:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(), autoflush=False, expire_on_commit=False
        )
    return _session_factory


def reset_engine(url: str | None = None) -> None:
    """Reset the process engine. Intended for tests and explicit reconfiguration."""
    global _engine, _session_factory
    if url:
        os.environ["JOBHUNTER_DATABASE_URL"] = url
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None

