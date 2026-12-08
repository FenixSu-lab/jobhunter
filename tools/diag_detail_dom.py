"""诊断职位详情页结构，用于抓取 JD 正文（打分需要 JD 关键词）"""
import asyncio
import json
import os
import sys
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

JS = r"""
JSON.stringify((() => {
  const sels = ['.job-sec-text', '.job-detail .job-sec-text', '[class*="job-sec"]',
                '.job-detail-section', '.job-description', '[class*="description"]',
                '.job-intro', '[class*="job-intro"]'];
  const counts = {};
  sels.forEach(s => { counts[s] = document.querySelectorAll(s).length; });

  const cand = document.querySelector('.job-sec-text') ||
               document.querySelector('[class*="job-sec"]');
  return {
    url: location.href,
    counts,
    jdFound: !!cand,
    jdHead: cand ? (cand.textContent||'').trim().slice(0, 600) : null
  };
})())
"""

async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    # 先到搜索页拿一个详情链接
    tab = await b.get("https://www.zhipin.com/web/geek/jobs?query=AI%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91&city=101210100")
    await tab.sleep(8)
    raw = await tab.evaluate(
        r"""
        JSON.stringify((() => {
          const a = document.querySelector('.job-card-box a[href*="/job_detail/"]');
          return a ? a.getAttribute('href') : null;
        })())
        """
    )
    if isinstance(raw, list) and raw: raw = raw[0]
    href = json.loads(raw) if isinstance(raw, str) else None
    if not href:
        print("no detail link found")
        return
    if href.startswith("/"): href = "https://www.zhipin.com" + href
    print("detail url:", href)
    await tab.get(href)
    await tab.sleep(6)
    raw = await tab.evaluate(JS)
    if isinstance(raw, list) and raw: raw = raw[0]
    info = json.loads(raw) if isinstance(raw, str) else None
    out = os.path.join(BASE_DIR, "output", "diag_detail_dom.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    print("written:", out)
    print("jdFound:", (info or {}).get("jdFound"))
    for k, v in ((info or {}).get("counts") or {}).items():
        print(f"  {k}: {v}")
    await tab.sleep(2)

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())