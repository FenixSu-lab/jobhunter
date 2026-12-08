from __future__ import annotations

import time
from contextlib import contextmanager

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from .database import Base, get_data_dir, get_engine, get_session_factory
from .seed import seed_default_workspace


LEGACY_APPLICATION_COLUMNS = {
    "task_id": "BIGINT NULL",
    "candidate_id": "BIGINT NULL",
    "resume_version_id": "BIGINT NULL",
    "platform_account_id": "BIGINT NULL",
    "outcome_status": "VARCHAR(32) DEFAULT 'unknown'",
    "outcome_updated_at": "DATETIME NULL",
}


def _add_legacy_columns(engine: Engine) -> None:
    inspector = inspect(engine)
    if "jh_applications" not in inspector.get_table_names():
        return
    existing = {
        column["name"] for column in inspector.get_columns("jh_applications")
    }
    with engine.begin() as conn:
        for name, ddl in LEGACY_APPLICATION_COLUMNS.items():
            if name not in existing:
                conn.execute(
                    text(f"ALTER TABLE jh_applications ADD COLUMN {name} {ddl}")
                )


@contextmanager
def _storage_init_lock():
    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    handle = (data_dir / "storage-init.lock").open("a+b")
    acquired = False
    try:
        deadline = time.monotonic() + 60
        while not acquired and time.monotonic() < deadline:
            try:
                try:
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except ImportError:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except OSError:
                time.sleep(0.1)
        if not acquired:
            raise RuntimeError("等待数据库初始化锁超时")
        yield
    finally:
        if acquired:
            try:
                handle.seek(0)
                try:
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                except ImportError:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()
        else:
            handle.close()


def initialize_storage(*, seed: bool = True) -> None:
    with _storage_init_lock():
        engine = get_engine()
        Base.metadata.create_all(engine)
        _add_legacy_columns(engine)
        if seed:
            with get_session_factory()() as session:
                seed_default_workspace(session)


def main() -> None:
    initialize_storage(seed=True)
    print("JobHunter control-plane schema is ready.")


if __name__ == "__main__":
    main()

