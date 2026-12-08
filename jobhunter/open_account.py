"""Open an existing account profile for manual maintenance and keep it open."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
from contextlib import contextmanager

from .control.database import get_data_dir
from .platforms.boss import BossZhipinAdapter
from .platforms.liepin import LiepinAdapter
from .platforms.zhilian import ZhilianAdapter

ADAPTERS = {
    "boss": BossZhipinAdapter,
    "zhilian": ZhilianAdapter,
    "liepin": LiepinAdapter,
}


@contextmanager
def _profile_lock(profile_dir: str):
    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(profile_dir.lower().encode("utf-8")).hexdigest()[:16]
    handle = (data_dir / f"manual-account-{key}.lock").open("a+b")
    acquired = False
    try:
        try:
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except ImportError:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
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


async def _run(platform: str, profile_dir: str) -> None:
    adapter = ADAPTERS[platform](profile_dir=profile_dir)
    with _profile_lock(profile_dir):
        await adapter.launch()
        try:
            print(f"account browser opened: {platform} {profile_dir}", flush=True)
            while adapter._browser is not None and not adapter._browser.stopped:
                await asyncio.sleep(2)
        finally:
            await adapter.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("platform", choices=sorted(ADAPTERS))
    parser.add_argument("profile_dir")
    args = parser.parse_args()
    if os.name == "nt":
        os.environ.setdefault("PYTHONUTF8", "1")
    asyncio.run(_run(args.platform, args.profile_dir))


if __name__ == "__main__":
    main()
