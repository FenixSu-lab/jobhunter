"""BOSS 一键登录：打开 Chrome，扫码后自动保存登录态（优雅退出）。

用法：
    python -u tools/boss_login.py

流程：
    1. 用固定 profile _userdata 启动 Chrome（headless=False）
    2. 已登录 -> 直接退出
    3. 未登录 -> 停在登录页，等你扫码（最多 10 分钟）
    4. 登录成功后等 3 秒，再 cdp.browser.close() 优雅退出（cookie 落盘）
"""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.boss import BossZhipinAdapter


async def main() -> None:
    a = BossZhipinAdapter()
    await a.launch()
    try:
        await a._tab.get(a.home_url)
        await a._tab.sleep(6)

        if await a.is_logged_in():
            print("[OK] 已是登录状态，无需扫码")
            return

        print("=" * 62)
        print("  需要扫码：请在弹出的 Chrome 窗口里用 BOSS App 扫码登录")
        print("  登录成功后脚本会自动保存并退出（最多等 10 分钟）")
        print("=" * 62)

        await a._tab.get(a.login_url)
        await a._tab.sleep(3)

        for i in range(120):
            await a._tab.sleep(5)
            if await a.is_logged_in():
                print("\n[OK] 登录成功，正在保存 cookie...")
                await a._tab.sleep(3)
                return
            if i % 6 == 5:
                print(f"  仍在等待扫码...（{(i + 1) * 5 // 60} 分钟）")

        print("[FAIL] 等待超时，未检测到登录")
    finally:
        await a.close()   # 优雅关闭，cookie 落盘
        print("[done] 浏览器已关闭")


asyncio.run(main())
