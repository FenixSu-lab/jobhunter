"""诊断 4：公司名搜索结果页的卡片结构（标题在哪个节点）。"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.zhilian import ZhilianAdapter


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()
        await a._tab.get(a._search_url("宇视科技", "653"))
        n = await a._wait_cards_ready(30)
        print("cards:", n)

        info = await a.eval_json(
            r"""
            JSON.stringify((() => {
              const cs = Array.from(document.querySelectorAll('.job-card')).slice(0, 3);
              return cs.map((c, i) => {
                const kids = Array.from(c.querySelectorAll('*'))
                  .filter(e => e.children.length === 0)
                  .map(e => ({
                    tag: e.tagName,
                    cls: (e.className||'').toString().slice(0, 60),
                    text: (e.textContent||'').trim().slice(0, 50)
                  }))
                  .filter(x => x.text)
                  .slice(0, 25);
                return {
                  i,
                  html: (c.outerHTML || '').slice(0, 300),
                  text: (c.textContent || '').trim().slice(0, 200),
                  leaves: kids
                };
              });
            })())
            """
        )
        print(json.dumps(info, ensure_ascii=False, indent=1))

        # 点击第 0 张，看面板
        await a._click_card(0)
        await a._tab.sleep(3)
        panel = await a._read_panel()
        print("\npanel title:", (panel or {}).get("title"))
        print("panel company:", (panel or {}).get("company"))
    finally:
        await a.close()


asyncio.run(main())
