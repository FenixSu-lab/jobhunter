"""诊断 3：公司名搜索下，卡片标题/面板标题是否对得上（以宇视为例）。"""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.zhilian import ZhilianAdapter


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()
        for kw in ("浙江宇视科技有限公司", "宇视科技"):
            print(f"\n===== 搜索「{kw}」 =====")
            await a._tab.get(a._search_url(kw, "653"))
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
            for c in cards or []:
                print(f"  [{c['i']:2d}] {c['title'][:40]} | {c['company'][:24]}")

            # 找 RD19
            target = -1
            for c in cards or []:
                if "RD19" in (c["title"] or "") or "软件开发工程师" in (c["title"] or ""):
                    target = c["i"]
                    break
            print("target idx:", target)

            if target >= 0:
                await a._click_card(target)
                await a._tab.sleep(3)
                panel = await a._read_panel()
                print("panel title:", (panel or {}).get("title"))
                print("panel company:", (panel or {}).get("company"))
                print("panel jd head:", ((panel or {}).get("jd") or "")[:100])
    finally:
        await a.close()


asyncio.run(main())
