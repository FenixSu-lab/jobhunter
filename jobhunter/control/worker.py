from __future__ import annotations

import argparse
import time
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import select

from .database import get_data_dir, get_session_factory
from .llm import DeepSeekClient
from .migrate import initialize_storage
from .models import Task, utcnow
from .task_runner import TaskExecutor


@contextmanager
def worker_lock():
    """Keep exactly one local worker process, releasing on process exit."""
    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    lock_path = data_dir / "worker.lock"
    handle = lock_path.open("a+b")
    if handle.tell() == 0:
        handle.write(b"0")
        handle.flush()
    handle.seek(0)
    acquired = False
    try:
        try:
            try:
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except ImportError:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("已有 JobHunter Worker 正在运行") from exc
        acquired = True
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


def recover_interrupted_tasks() -> int:
    with get_session_factory()() as session:
        tasks = session.scalars(
            select(Task).where(Task.status == "running")
        ).all()
        for task in tasks:
            if task.cancel_requested:
                task.status = "cancelled"
                task.error = ""
            else:
                task.status = "needs_human"
                task.error = "Worker 重启时任务仍处于发送阶段，为避免重复投递需人工确认"
            task.finished_at = utcnow()
        session.commit()
        return len(tasks)


def claim_next_task() -> int | None:
    with get_session_factory()() as session:
        task = session.scalar(
            select(Task)
            .where(Task.status == "queued")
            .order_by(Task.created_at, Task.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if task is None:
            return None
        task.status = "running"
        task.started_at = utcnow()
        session.commit()
        return task.id


def run_once() -> str:
    initialize_storage(seed=True)
    task_id = claim_next_task()
    if task_id is None:
        return "idle"
    executor = TaskExecutor(get_session_factory(), DeepSeekClient())
    return executor.run(task_id)


def main() -> None:
    parser = argparse.ArgumentParser(prog="jobhunter-worker")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--poll", type=float, default=2.0)
    args = parser.parse_args()
    with worker_lock():
        initialize_storage(seed=True)
        recovered = recover_interrupted_tasks()
        if recovered:
            print(f"Recovered {recovered} interrupted task(s).")
        if args.once:
            print(run_once())
            return
        print("JobHunter worker started.")
        while True:
            status = run_once()
            if status == "idle":
                time.sleep(args.poll)
            else:
                print(f"Task finished: {status}")


if __name__ == "__main__":
    main()

