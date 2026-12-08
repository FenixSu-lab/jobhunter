"""深挖智联简历页：SPA 加载、iframe、真实控件容器"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

DEEP = r"""
JSON.stringify((() => {
  const frames = Array.from(document.querySelectorAll('iframe')).map(f => f.src || '(no src)');
  const txt = (document.body.innerText || '');
  const sels = ['input','textarea','[contenteditable="true"]','button','a',
                '[class*="resume"]','[class*="form"]','[class*="edit"]'];
  const counts = {};
  sels.forEach(s => { try { counts[s] = document.querySelectorAll(s).length; } catch(e){ counts[s]=-1; } });
  return {
    url: location.href,
    title: document.title,
    bodyLen: txt.length,
    head: txt.slice(0, 400),
    iframes: frames,
    counts,
  };
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        for url in ["https://c.zhaopin.com/resume/",
                    "https://www.zhaopin.com/resume/",
                    "https://i.zhaopin.com/resume/"]:
            await a._tab.get(url)
            await a._tab.sleep(10)
            d = await a.eval_json(DEEP)
            print(f"\n=== {url}")
            print("  实际:", (d or {}).get("url"))
            print("  标题:", (d or {}).get("title"))
            print("  bodyLen:", (d or {}).get("bodyLen"))
            print("  iframes:", (d or {}).get("iframes"))
            print("  counts:", (d or {}).get("counts"))
            print("  head:", ((d or {}).get("head") or "")[:220].replace("\n", " | "))
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())