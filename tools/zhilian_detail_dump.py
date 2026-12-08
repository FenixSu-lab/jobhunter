"""点开智联职位卡片后，dump 详情面板与所有按钮"""
import asyncio
import io
import json
import os
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

DUMP = r"""
JSON.stringify((() => {
  const vis = e => e.offsetParent !== null;
  const panel = document.querySelector('.job-split-layout__right, [class*="detail-panel"], .job-detail');
  const btns = Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
    .filter(vis)
    .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,60),
                text:(e.textContent||'').trim().slice(0,14)}))
    .filter(b => b.text && b.text.length <= 14);
  const seen = new Set();
  const uniq = btns.filter(b => { if (seen.has(b.text)) return false; seen.add(b.text); return true; });
  return {
    url: location.href,
    panelFound: !!panel,
    panelCls: panel ? (panel.className||'').toString().slice(0,60) : '',
    panelText: panel ? (panel.textContent||'').trim().slice(0,150) : '',
    hasApplySelector: !!document.querySelector('button.job-detail-summary__apply'),
    buttons: uniq.slice(0, 30)
  };
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get(f"https://www.zhaopin.com/jobs/?kw={quote('大模型应用开发')}&jl=653")
        n = 0
        for _ in range(10):
            await a._tab.sleep(2)
            n = await a.eval_json("JSON.stringify(document.querySelectorAll('.job-card').length)")
            if isinstance(n, int) and n > 0:
                break
        print("卡片数:", n)

        # 点第一张
        r = await a.eval_json(
            "JSON.stringify((() => { const c=document.querySelectorAll('.job-card')[0];"
            "if(!c) return {ok:false}; c.click(); return {ok:true, cls:(c.className||'').toString()}; })())")
        print("点击卡片:", r)

        for wait in (2, 3, 5):
            await a._tab.sleep(wait)
            d = await a.eval_json(DUMP)
            print(f"\n[点击后累计 {wait}s] panelFound={d.get('panelFound')} applySelector={d.get('hasApplySelector')}")
            print("  panelCls:", d.get("panelCls"))
            print("  panelText:", (d.get("panelText") or "").replace("\n", " | ")[:120])
            if d.get("hasApplySelector"):
                break

        d = await a.eval_json(DUMP)
        print("\n可见按钮:")
        for b in d.get("buttons") or []:
            print(f"  {b['tag']} .{b['cls'][:40]} -> {b['text']}")
        with io.open("output/zhilian_detail_dump.json", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())