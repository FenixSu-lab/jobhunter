"""猎聘一键登录：使用固定 profile，登录后优雅关闭以保存会话。"""

import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.liepin import LiepinAdapter


async def main() -> None:
    adapter = LiepinAdapter()
    await adapter.launch()
    try:
        result = await adapter.ensure_login(max_wait=600)
        print("[OK]" if result.ok else "[FAIL]", result.detail)
    finally:
        await adapter.close()
        print("[done] 浏览器已关闭，登录态已保存")


asyncio.run(main())
