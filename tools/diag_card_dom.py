"""dump 单个职位卡片的完整 DOM 结构，用于校准字段选择器"""
import asyncio
import json
import os
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

JS = r"""
JSON.stringify((() => {
  const card = document.querySelector('.job-card-box');
  if (!card) return {error: 'no card'};

  // 列出卡片内所有带 class 的元素及其文本，找公司名/薪资所在
  const nodes = Array.from(card.querySelectorAll('*'))
    .filter(e => e.children.length === 0 && (e.textContent||'').trim())
    .map(e => ({
      tag: e.tagName,
      cls: (e.className||'').toString().slice(0,70),
      text: (e.textContent||'').trim().slice(0,40)
    }));

  return {
    cardClass: (card.className||'').toString(),
    cardText: (card.textContent||'').trim().slice(0,300),
    leafNodes: nodes.slice(0, 40)
  };
})())
"""

async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    tab = await b.get("https://www.zhipin.com/web/geek/jobs?query=AI%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91&city=101210100")
    await tab.sleep(8)
    raw = await tab.evaluate(JS)
    if isinstance(raw, list) and raw: raw = raw[0]
    info = json.loads(raw) if isinstance(raw, str) else None
    out = os.path.join(BASE_DIR, "output", "diag_card_dom.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    print("written:", out)
    print("cardClass:", (info or {}).get("cardClass"))
    print("leafNodes:")
    for n in (info or {}).get("leafNodes", []):
        print("  ", n["tag"], "|", n["cls"], "|", n["text"])
    await tab.sleep(2)

if __name__ == "__main__":
    asyncio.run(main())