"""诊断 BOSS 搜索结果页真实 DOM 结构"""
import asyncio
import json
import os
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

JS = r"""
JSON.stringify((() => {
  // 统计候选容器
  const sels = ['li.job-card-wrapper', '.job-card-wrapper', 'li.job-card-body',
                '.job-list-box li', 'ul.job-list-box li', '.search-job-result li',
                'a[href*="/job_detail/"]', 'a[href*="/web/geek/job"]',
                '.job-card-box', '.job-card-left'];
  const counts = {};
  sels.forEach(s => { counts[s] = document.querySelectorAll(s).length; });

  // 找含"立即沟通"的元素，往上找职位容器
  const commBtns = Array.from(document.querySelectorAll('a,button,div'))
    .filter(e => /立即沟通|继续沟通/.test((e.textContent||'').trim()));
  let sample = null;
  if (commBtns.length) {
    let el = commBtns[0];
    for (let i=0;i<8 && el;i++){
      el = el.parentElement;
      if (el && (el.textContent||'').trim().length > 30) {
        sample = {depth:i, tag:el.tagName, cls:(el.className||'').toString().slice(0,80),
                  text:(el.textContent||'').trim().slice(0,200)};
        break;
      }
    }
  }
  return {
    url: location.href,
    title: document.title,
    counts,
    commBtnCount: commBtns.length,
    sample,
    bodyHead: (document.body.innerText||'').slice(0, 300)
  };
})())
"""

async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    tab = await b.get("https://www.zhipin.com/web/geek/job?query=AI%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91&city=101210100")
    await tab.sleep(8)
    raw = await tab.evaluate(JS)
    if isinstance(raw, list) and raw: raw = raw[0]
    info = json.loads(raw) if isinstance(raw, str) else None
    out = os.path.join(BASE_DIR, "output", "diag_search_dom.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    print("已写入:", out)
    # 只打印 ASCII 安全的关键统计
    print("url:", info.get("url"))
    print("commBtnCount:", info.get("commBtnCount"))
    for k, v in (info.get("counts") or {}).items():
        print(f"  {k}: {v}")
    await tab.sleep(2)

if __name__ == "__main__":
    asyncio.run(main())