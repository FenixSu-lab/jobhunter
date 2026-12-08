"""诊断 BOSS直聘 登录态：返回 JSON 字符串，规避 nodriver evaluate 的返回值包装问题"""
import asyncio
import json
import os
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

JS = r"""
JSON.stringify({
  url: location.href,
  title: document.title,
  hasLogout: /退出登录|退出/.test(document.body.innerText || ''),
  hasLoginReg: /登录\/注册/.test(document.body.innerText || ''),
  cookies: document.cookie,
  head: (document.body.innerText || '').slice(0, 400)
})
"""

async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    tab = await b.get("https://www.zhipin.com")
    await tab.sleep(6)

    raw = await tab.evaluate(JS)
    # nodriver 可能把返回值包装成 list
    if isinstance(raw, list) and raw:
        raw = raw[0]
    if isinstance(raw, str):
        info = json.loads(raw)
    else:
        print("原始返回:", repr(raw)[:500])
        return

    print("URL:", info["url"])
    print("TITLE:", info["title"])
    print("hasLogout:", info["hasLogout"])
    print("hasLoginReg:", info["hasLoginReg"])
    print("COOKIES:", info["cookies"][:300])
    print("--- 页面文本开头 ---")
    print(info["head"])
    await tab.sleep(2)

if __name__ == "__main__":
    asyncio.run(main())