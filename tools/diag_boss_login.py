"""诊断 BOSS 登录态：profile 是否存在、cookie 名单、页面状态。"""
import asyncio
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.boss import PROFILE_DIR, BossZhipinAdapter


async def main() -> None:
    print("profile:", PROFILE_DIR, "exists:", os.path.isdir(PROFILE_DIR))
    cookie_db = os.path.join(PROFILE_DIR, "Default", "Cookies")
    print("Cookies DB:", cookie_db, "exists:", os.path.exists(cookie_db),
          "mtime:", os.path.getmtime(cookie_db) if os.path.exists(cookie_db) else None)

    a = BossZhipinAdapter()
    await a.launch()
    try:
        await a._tab.get("https://www.zhipin.com")
        await a._tab.sleep(8)
        print("logged in:", await a.is_logged_in())

        info = await a.eval_json(
            "JSON.stringify((() => ({"
            "  url: location.href,"
            "  title: document.title,"
            "  cookie_names: document.cookie.split(';').map(c => c.split('=')[0].trim()),"
            "  head: (document.body.innerText || '').slice(0, 200)"
            "}))())"
        )
        print("url:", (info or {}).get("url"))
        print("title:", (info or {}).get("title"))
        print("cookies:", (info or {}).get("cookie_names"))
        print("head:", ((info or {}).get("head") or "").replace("\n", " | ")[:200])
    finally:
        await a.close()


asyncio.run(main())
