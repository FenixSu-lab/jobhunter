"""精确 dump 智联职位卡片结构 + 验证 FDE 搜索为何 0 条"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

CARD = r"""
JSON.stringify((() => {
  const cards = Array.from(document.querySelectorAll('.job-card')).slice(0, 2);
  return cards.map(c => {
    const leaves = Array.from(c.querySelectorAll('*'))
      .filter(e => e.children.length === 0 && (e.textContent||'').trim())
      .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,60),
                  text:(e.textContent||'').trim().slice(0,50)}));
    return {cardCls:(c.className||'').toString(), html:c.outerHTML.slice(0,900), leaves:leaves.slice(0,25)};
  });
})())
"""

PROBE_PAGE = r"""
JSON.stringify((() => {
  const t = document.body.innerText || '';
  return {url: location.href, cards: document.querySelectorAll('.job-card').length,
          emptyHint: /没有找到|暂无相关|无搜索结果/.test(t),
          head: t.slice(0, 200)};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        # A. 看 FDE 搜索为什么不返回
        for kw, code in [("FDE", "653"), ("AI应用交付", "653"), ("大模型应用开发", "653")]:
            from urllib.parse import quote
            url = f"https://www.zhaopin.com/jobs/?kw={quote(kw)}&jl={code}"
            await a._tab.get(url)
            await a._tab.sleep(7)
            p = await a.eval_json(PROBE_PAGE)
            print(f"\n[搜索 {kw}]")
            print("  url:", (p or {}).get("url"))
            print("  卡片数:", (p or {}).get("cards"), "| 空提示:", (p or {}).get("emptyHint"))
            print("  head:", ((p or {}).get("head") or "").replace("\n", " | ")[:120])

        # B. dump 卡片结构
        from urllib.parse import quote
        await a._tab.get(f"https://www.zhaopin.com/jobs/?kw={quote('大模型应用开发')}&jl=653")
        await a._tab.sleep(8)
        d = await a.eval_json(CARD)
        with io.open("output/zhilian_card_struct.json", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        for i, c in enumerate(d or []):
            print(f"\n=== 卡片{i} cls={c['cardCls']} ===")
            for l in c["leaves"]:
                print(f"   {l['tag']} .{l['cls'][:38]} -> {l['text']}")
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())