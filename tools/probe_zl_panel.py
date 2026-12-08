"""诊断 8：JD 只抓到标签行时，面板里到底有没有正文（以海康 AI agent 为例）。"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.zhilian import ZhilianAdapter

DUMP_JS = r"""
JSON.stringify((() => {
  const panel = document.querySelector('.job-split-layout__right');
  if (!panel) return {ok:false};
  const vis = e => e && e.offsetParent !== null;
  const txt = (panel.textContent || '').trim();
  const secs = Array.from(panel.querySelectorAll('[class*="section"],[class*="detail"]'))
    .map(e => ({
      cls: (e.className||'').toString().slice(0,70),
      len: (e.textContent||'').trim().length,
      head: (e.textContent||'').trim().slice(0, 60)
    }))
    .filter(x => x.len > 20)
    .sort((a, b) => b.len - a.len)
    .slice(0, 15);
  const expand = Array.from(panel.querySelectorAll('*'))
    .filter(vis).map(e => (e.textContent||'').trim())
    .filter(t => t && t.length <= 8 && /展开|更多|全部|收起/.test(t));
  return {
    url: location.href,
    panel_len: txt.length,
    panel_head: txt.slice(0, 200),
    panel_tail: txt.slice(-300),
    secs,
    expand: Array.from(new Set(expand)).slice(0, 10),
    scroll_h: panel.scrollHeight,
    client_h: panel.clientHeight
  };
})())
"""


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()
        await a._tab.get(a._search_url("AI agent", "653"))
        n = await a._wait_cards_ready(30)
        print("cards:", n)

        cards = await a.eval_json(
            "JSON.stringify(Array.from(document.querySelectorAll('.job-card')).map((c, i) => {"
            "  const t = c.querySelector('.vue-clamp__text');"
            "  const co = c.querySelector('.job-card__company-name');"
            "  return {i, title: t ? (t.textContent||'').trim() : '',"
            "          company: co ? (co.textContent||'').trim() : ''};"
            "}))"
        )
        idx = -1
        for c in cards or []:
            print(f"  [{c['i']:2d}] {c['title'][:34]} | {c['company'][:20]}")
            if "海康" in (c["company"] or "") or "AI agent" in (c["title"] or ""):
                idx = c["i"]
        print("pick:", idx)
        if idx < 0:
            return

        await a._click_card(idx)
        await a._tab.sleep(4)
        dump = await a.eval_json(DUMP_JS)
        print("\n===== PANEL =====")
        print(json.dumps(dump, ensure_ascii=False, indent=1)[:3000])

        # 滚到底再抓一次
        await a.eval_json(
            "JSON.stringify((() => {"
            "const p = document.querySelector('.job-split-layout__right');"
            "if (p) p.scrollTop = p.scrollHeight; return true;"
            "})())"
        )
        await a._tab.sleep(3)
        dump2 = await a.eval_json(DUMP_JS)
        print("\n===== AFTER SCROLL =====")
        print("panel_len:", (dump2 or {}).get("panel_len"))
        print("secs:", json.dumps((dump2 or {}).get("secs"), ensure_ascii=False)[:1500])
    finally:
        await a.close()


asyncio.run(main())
