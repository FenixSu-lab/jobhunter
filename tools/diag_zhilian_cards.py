"""探智联：城市码验证 + 卡片字段 + 详情面板投递按钮"""
import asyncio
import json
import os
import sys
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_profile_zhilian")

CARDS = r"""
JSON.stringify((() => {
  const cards = Array.from(document.querySelectorAll('.job-card')).slice(0, 6);
  return {
    url: location.href,
    total: document.querySelectorAll('.job-card').length,
    cards: cards.map(c => {
      const pick = s => { const n = c.querySelector(s); return n ? (n.textContent||'').trim() : ''; };
      return {
        cls: (c.className||'').toString(),
        title: pick('.job-card__title') || pick('[class*="title"]'),
        salary: pick('.job-card__salary'),
        company: pick('.job-card__company') || pick('[class*="company"]'),
        city: pick('[class*="city"]') || pick('[class*="address"]') || pick('[class*="area"]'),
        allText: (c.textContent||'').trim().slice(0, 160),
      };
    })
  };
})())
"""

DETAIL = r"""
JSON.stringify((() => {
  // 右侧详情面板
  const panel = document.querySelector('.job-detail, [class*="job-detail"], .job-split-layout__right, [class*="detail-panel"]');
  const btns = Array.from(document.querySelectorAll('a,button,div[class*="btn"],span[class*="btn"]'))
    .map(b => ({tag:b.tagName, cls:(b.className||'').toString().slice(0,70),
                text:(b.textContent||'').trim().slice(0,16), vis: b.offsetParent!==null}))
    .filter(b => b.vis && b.text && b.text.length < 16)
    .filter(b => /投递|沟通|聊|申请|立即|收藏/.test(b.text));
  return {
    panelFound: !!panel,
    panelCls: panel ? (panel.className||'').toString().slice(0,80) : null,
    panelText: panel ? (panel.textContent||'').trim().slice(0,300) : null,
    btns: btns.slice(0, 15),
  };
})())
"""


async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    try:
        # 试城市码 653 = 杭州？
        for code in ("653", "530"):
            tab = await b.get(f"https://www.zhaopin.com/jobs/?kw=AI%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91&jl={code}")
            await tab.sleep(8)
            raw = await tab.evaluate(CARDS)
            if isinstance(raw, list) and raw:
                raw = raw[0]
            info = json.loads(raw) if isinstance(raw, str) else {}
            print(f"\n===== jl={code} =====")
            print("url:", info.get("url"))
            print("卡片数:", info.get("total"))
            for c in (info.get("cards") or [])[:4]:
                print(f"  标题={c['title'][:40]!r} 薪资={c['salary']!r} 公司={c['company'][:20]!r} 城市={c['city'][:20]!r}")
            # 城市码判断：看文本里是否有 杭州 字样
            txt = " ".join(c.get("allText","") for c in (info.get("cards") or []))
            print("  结果里出现「杭州」:", "杭州" in txt, "| 出现「北京」:", "北京" in txt)

        # 点第一张卡片看详情面板
        tab = await b.get("https://www.zhaopin.com/jobs/?kw=AI%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91")
        await tab.sleep(8)
        await tab.evaluate(r"""JSON.stringify((() => {
          const c = document.querySelector('.job-card'); if (c) c.click(); return true;})())""")
        await tab.sleep(4)
        raw = await tab.evaluate(DETAIL)
        if isinstance(raw, list) and raw:
            raw = raw[0]
        d = json.loads(raw) if isinstance(raw, str) else {}
        print("\n===== 详情面板 =====")
        print("panelFound:", d.get("panelFound"), "| panelCls:", d.get("panelCls"))
        print("panelText:", (d.get("panelText") or "")[:200].replace("\n", " | "))
        print("按钮:")
        for x in (d.get("btns") or []):
            print(f"   {x['tag']} .{x['cls']} -> {x['text']}")
    finally:
        try:
            b.stop()
        except Exception:
            pass


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())