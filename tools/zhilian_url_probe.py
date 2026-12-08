"""检查智联点击卡片是否产生独立详情 URL / 新标签页"""
import asyncio
import io
import json
import os
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get(f"https://www.zhaopin.com/jobs/?kw={quote('大模型应用开发')}&jl=653")
        for _ in range(10):
            await a._tab.sleep(2)
            n = await a.eval_json("JSON.stringify(document.querySelectorAll('.job-card').length)")
            if isinstance(n, int) and n > 0:
                break
        print("卡片数:", n)

        before = await a.current_url()
        print("点击前 URL:", before)

        # 看卡片有没有 href / data 属性
        attrs = await a.eval_json(
            r"""
            JSON.stringify((() => {
              const c = document.querySelectorAll('.job-card')[0];
              if (!c) return null;
              const a1 = c.querySelector('a[href]');
              return {
                cardAttrs: Array.from(c.attributes).map(x => [x.name, (x.value||'').slice(0,60)]),
                firstHref: a1 ? a1.getAttribute('href') : null,
                outerStart: c.outerHTML.slice(0, 400)
              };
            })())
            """)
        print("卡片属性:", json.dumps(attrs, ensure_ascii=False)[:700])

        await a.eval_json("JSON.stringify((() => { document.querySelectorAll('.job-card')[0].click(); return true; })())")
        await a._tab.sleep(4)
        after = await a.current_url()
        print("\n点击后 URL:", after)
        print("URL 变化:", before != after)

        tabs = await a._browser.tabs
        print("打开标签页数:", len(tabs))
        for t in tabs:
            print("  ", (t.url or '')[:90])
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())