"""探测智联登录后状态 + 在线简历编辑页结构"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

INFO = r"""
JSON.stringify((() => {
  const txt = document.body.innerText || '';
  const pickNames = () => Array.from(document.querySelectorAll('a,button,span,div'))
    .filter(e => e.offsetParent !== null)
    .map(e => (e.textContent||'').trim())
    .filter(t => t && t.length <= 10 && /登录|注册|我的|简历|欢迎|退出|个人/.test(t))
    .filter((v,i,a) => a.indexOf(v) === i).slice(0, 25);
  return {
    url: location.href,
    title: document.title,
    hasLoginReg: /登录\/注册|登录\s*\/\s*注册/.test(txt),
    cookies: document.cookie,
    cookieNames: document.cookie.split(';').map(s=>s.trim().split('=')[0]).filter(Boolean),
    navTexts: pickNames(),
    head: txt.slice(0, 260)
  };
})())
"""

FORM = r"""
JSON.stringify((() => {
  const ctrls = Array.from(document.querySelectorAll('input,textarea,select,[contenteditable="true"]'));
  return {
    url: location.href,
    count: ctrls.length,
    items: ctrls.slice(0, 60).map(el => {
      let lab = '';
      let p = el.closest('div,li,section');
      let n = 0;
      while (p && n < 3 && !lab) { lab = (p.textContent||'').trim().slice(0,40); p = p.parentElement; n++; }
      return {tag: el.tagName, type: el.type||'', ph: el.placeholder||'',
              name: el.name||'', val: (el.value||'').slice(0,40), label: lab, ed: el.isContentEditable?true:false};
    })
  };
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        info = await a.eval_json(INFO)
        print("URL:", info.get("url"))
        print("hasLoginReg:", info.get("hasLoginReg"))
        print("cookieNames:", info.get("cookieNames"))
        print("navTexts:", info.get("navTexts"))
        print("head:", (info.get("head") or "")[:150].replace("\n", " | "))

        for url in ["https://www.zhaopin.com/resume/",
                    "https://c.zhaopin.com/resume/",
                    "https://www.zhaopin.com/resume/edit"]:
            await a._tab.get(url)
            await a._tab.sleep(5)
            cur = await a.current_url()
            f = await a.eval_json(FORM)
            print(f"\n=== 尝试 {url}")
            print("  实际:", cur[:80])
            print("  控件数:", (f or {}).get("count"))
            if (f or {}).get("count"):
                for it in (f["items"] or [])[:12]:
                    print(f"    {it['tag']}/{it['type']} ph={it['ph'][:18]!r} label={it['label'][:28]!r}")
                with io.open("output/zhilian_resume_form.json", "w", encoding="utf-8") as fp:
                    json.dump(f, fp, ensure_ascii=False, indent=1)
                break
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())