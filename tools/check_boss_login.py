"""BOSS 登录态自检：验证 profile 复用是否成功（不扫码就应为 True）。"""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.boss import BossZhipinAdapter


async def main() -> None:
    a = BossZhipinAdapter()
    await a.launch()
    try:
        ok = await a.is_logged_in()
        print("logged in:", ok)
        if not ok:
            print("未复用登录态：检查 _userdata 是否被删/被换，或上次是否被强制 kill")
    finally:
        await a.close()


asyncio.run(main())
