"""猎聘登录态自检：不扫码时应返回 True。"""

import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.liepin import LiepinAdapter


async def main() -> None:
    adapter = LiepinAdapter()
    await adapter.launch()
    try:
        print("logged in:", await adapter.is_logged_in())
    finally:
        await adapter.close()


asyncio.run(main())
