"""探测智联招聘（zhaopin.com）的站点结构、登录态与搜索页 DOM。

用于实现 jobhunter/platforms/zhilian.py（复用同一套 PlatformAdapter 接口）
"""
import asyncio
import json
import os
import sys
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_profile_zhilian")

PROBE = r"""
JSON.stringify((() => {
  const txt = (document.body.innerText || '');
  const sels = [
    '.joblist-box__item', '.job-list-box__item', '[class*="joblist"] [class*="item"]',
    '.joblist-item', '[class*="job-item"]', '[class*="position-item"]',
    'a[href*="/jobdetail/"]', 'a[href*="/jobs/"]', '[class*="jobinfo"]',
    '[class*="company-name"]', '[class*="salary"]',
  ];
  const counts = {};
  sels.forEach(s => { try { counts[s] = document.querySelectorAll(s).length; } catch(e) { counts[s] = -1; } });

  return {
    url: location.href,
    title: document.title,
    textHead: txt.slice(0, 400),
    hasLoginWord: /登录|注册/.test(txt),
    hasLogoutWord: /退出|我的简历|个人中心/.test(txt),
    cookies: document.cookie.slice(0, 800),
    cookieNames: document.cookie.split(';').map(s => s.trim().split('=')[0]).filter(Boolean),
    counts,
  };
})())
"""


async def probe(url, label):
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    try:
        tab = await b.get(url)
        await tab.sleep(8)
        raw = await tab.evaluate(PROBE)
        if isinstance(raw, list) and raw:
            raw = raw[0]
        info = json.loads(raw) if isinstance(raw, str) else {}
        print(f"\n===== {label} =====")
        print("url:", info.get("url"))
        print("title:", info.get("title"))
        print("hasLoginWord:", info.get("hasLoginWord"), "| hasLogoutWord:", info.get("hasLogoutWord"))
        print("cookieNames:", info.get("cookieNames"))
        print("textHead:", (info.get("textHead") or "")[:200].replace("\n", " | "))
        print("selector 命中:")
        for k, v in (info.get("counts") or {}).items():
            print(f"   {v:>4}  {k}")
        return info
    finally:
        try:
            b.stop()
        except Exception:
            pass


async def main():
    # 1) 首页
    await probe("https://www.zhaopin.com", "智联首页")
    # 2) 搜索页（杭州 jl=530）
    await probe("https://sou.zhaopin.com/?kw=AI%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91&jl=530", "智联搜索页")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())