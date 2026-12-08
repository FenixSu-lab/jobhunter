"""深挖智联搜索页：找职位卡片容器 + 城市码"""
import asyncio
import json
import os
import sys
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_profile_zhilian")

DEEP = r"""
JSON.stringify((() => {
  const out = {};

  // 1) 以 salary 元素为锚点，向上回溯找卡片容器
  const sal = document.querySelector('[class*="salary"]');
  if (sal) {
    const chain = [];
    let el = sal;
    for (let i = 0; i < 8 && el; i++) {
      chain.push({
        depth: i,
        tag: el.tagName,
        cls: (el.className || '').toString().slice(0, 90),
        textLen: (el.textContent || '').trim().length,
        text: (el.textContent || '').trim().slice(0, 120),
      });
      el = el.parentElement;
    }
    out.salaryChain = chain;

    // 卡片内的链接
    let card = sal.parentElement;
    for (let i = 0; i < 6 && card; i++) {
      const links = card.querySelectorAll('a[href]');
      if (links.length) {
        out.cardLinks = Array.from(links).slice(0, 6).map(a => ({
          href: a.getAttribute('href'),
          text: (a.textContent || '').trim().slice(0, 30),
        }));
        out.cardCls = (card.className || '').toString();
        break;
      }
      card = card.parentElement;
    }
  }

  // 2) 找城市链接 -> 取杭州的 jl 码
  const cityLinks = Array.from(document.querySelectorAll('a[href*="jl="]'))
    .map(a => ({ text: (a.textContent || '').trim(), href: a.getAttribute('href') }))
    .filter(x => /杭州|上海|北京|深圳/.test(x.text))
    .slice(0, 12);
  out.cityLinks = cityLinks;

  // 3) 统计常见容器
  const counts = {};
  ['[class*="joblist"]', '[class*="job-list"]', '[class*="positionlist"]',
   '[class*="position-list"]', 'li[class*="item"]', '[class*="jobCard"]',
   '[class*="job-card"]', '[class*="search-result"]'].forEach(s => {
    try { counts[s] = document.querySelectorAll(s).length; } catch(e) { counts[s] = -1; }
  });
  out.counts = counts;

  return out;
})())
"""


async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    try:
        tab = await b.get("https://www.zhaopin.com/jobs/?kw=AI%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91")
        await tab.sleep(9)
        raw = await tab.evaluate(DEEP)
        if isinstance(raw, list) and raw:
            raw = raw[0]
        info = json.loads(raw) if isinstance(raw, str) else {}
        out = os.path.join(BASE_DIR, "output", "diag_zhilian_deep.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
        print("written:", out)
        print("\n--- 容器候选 ---")
        for k, v in (info.get("counts") or {}).items():
            print(f"  {v:>4}  {k}")
        print("\n--- salary 向上回溯 ---")
        for c in (info.get("salaryChain") or []):
            print(f"  d{c['depth']} {c['tag']} .{c['cls']} len={c['textLen']}")
            print(f"       {c['text'][:100]}")
        print("\n--- 卡片内链接 ---")
        print("cardCls:", info.get("cardCls"))
        for l in (info.get("cardLinks") or []):
            print("  ", l)
        print("\n--- 城市链接 ---")
        for c in (info.get("cityLinks") or []):
            print("  ", c["text"], "->", c["href"])
    finally:
        try:
            b.stop()
        except Exception:
            pass


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())