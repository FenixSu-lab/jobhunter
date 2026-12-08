"""精确 dump 智联职位卡片（延长等待 + 先确认卡片存在）"""
import asyncio
import io
import json
import os
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

CARD = r"""
JSON.stringify((() => {
  const cards = Array.from(document.querySelectorAll('.job-card'));
  const out = cards.slice(0, 2).map(c => {
    const leaves = Array.from(c.querySelectorAll('*'))
      .filter(e => e.children.length === 0 && (e.textContent||'').trim())
      .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,70),
                  text:(e.textContent||'').trim().slice(0,60)}));
    return {cardCls:(c.className||'').toString(), leaves:leaves.slice(0,30)};
  });
  return {n: cards.length, cards: out};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get(f"https://www.zhaopin.com/jobs/?kw={quote('大模型应用开发')}&jl=653")
        # 等卡片出现
        for i in range(6):
            await a._tab.sleep(4)
            n = await a.eval_json("JSON.stringify(document.querySelectorAll('.job-card').length)")
            print(f"  等待 {(i+1)*4}s 卡片数: {n}")
            if isinstance(n, int) and n > 0:
                break

        d = await a.eval_json(CARD)
        with io.open("output/zhilian_card_struct.json", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        print("\n卡片数:", (d or {}).get("n"))
        for i, c in enumerate((d or {}).get("cards") or []):
            print(f"\n=== 卡片{i} cls={c['cardCls'][:50]} ===")
            for l in c["leaves"]:
                print(f"   {l['tag']} .{l['cls'][:44]} -> {l['text']}")
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())