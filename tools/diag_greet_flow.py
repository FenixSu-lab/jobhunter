"""诊断 BOSS 沟通/打招呼流程的真实 DOM 变化"""
import asyncio
import json
import os
import sys
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

PROBE = r"""
JSON.stringify((() => {
  const txt = (document.body.innerText||'').slice(0, 200);
  const btns = Array.from(document.querySelectorAll('a,button'))
    .map(b => ({tag:b.tagName, cls:(b.className||'').toString().slice(0,50),
                text:(b.textContent||'').trim().slice(0,20),
                vis: b.offsetParent !== null}))
    .filter(b => b.vis && b.text && b.text.length < 15)
    .filter(b => /沟通|发送|投递|继续|聊聊/.test(b.text));
  const tas = Array.from(document.querySelectorAll('textarea,[contenteditable="true"]'))
    .map(t => ({tag:t.tagName, cls:(t.className||'').toString().slice(0,60),
                ph:t.placeholder||'', vis: t.offsetParent !== null}));
  return {url: location.href, title: document.title, head: txt, btns, tas};
})())
"""

async def dump(tab, label):
    raw = await tab.evaluate(PROBE)
    if isinstance(raw, list) and raw: raw = raw[0]
    info = json.loads(raw) if isinstance(raw, str) else None
    print(f"\n--- {label} ---")
    print("url:", (info or {}).get("url"))
    print("head:", (info or {}).get("head", "")[:150].replace("\n", " | "))
    print("相关按钮:", json.dumps((info or {}).get("btns", []), ensure_ascii=False)[:600])
    print("输入框:", json.dumps((info or {}).get("tas", []), ensure_ascii=False)[:400])
    return info

async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)

    # 1) 搜索页
    tab = await b.get("https://www.zhipin.com/web/geek/jobs?query=AI&city=101210100")
    await tab.sleep(8)
    await dump(tab, "搜索结果页")

    # 2) 拿一个职位详情链接
    raw = await tab.evaluate(
        r"""JSON.stringify((() => {
          const a = document.querySelector('.job-card-box a[href*="/job_detail/"]');
          return a ? a.getAttribute('href') : null;
        })())"""
    )
    if isinstance(raw, list) and raw: raw = raw[0]
    href = json.loads(raw) if isinstance(raw, str) else None
    if not href:
        print("no link"); return
    if href.startswith("/"): href = "https://www.zhipin.com" + href

    # 3) 职位详情页
    await tab.get(href)
    await tab.sleep(6)
    await dump(tab, "职位详情页")

    # 4) 点击立即沟通
    clicked = await tab.evaluate(
        r"""JSON.stringify((() => {
          const b = Array.from(document.querySelectorAll('a,button'))
            .find(x => /立即沟通|继续沟通/.test((x.textContent||'').trim()));
          if (b) { b.click(); return true; }
          return false;
        })())"""
    )
    if isinstance(clicked, list) and clicked: clicked = clicked[0]
    print("\n点击沟通按钮:", clicked)
    await tab.sleep(5)
    await dump(tab, "点击沟通后")

    # 5) 列出所有窗口
    print("\n窗口数:", len(b.windows) if hasattr(b, "windows") else "?")
    await tab.sleep(3)

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())