"""dump 智联简历页(i.zhaopin.com/resume)全部控件与按钮，用于映射填写方式"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

JS = r"""
JSON.stringify((() => {
  const inputs = Array.from(document.querySelectorAll('input,textarea')).map((el,i) => {
    let lab=''; let p=el.closest('div,li,section,form'); let n=0;
    while(p && n<4 && !lab){ lab=(p.textContent||'').trim().slice(0,50); p=p.parentElement; n++; }
    return {i, tag:el.tagName, type:el.type||'', ph:el.placeholder||'',
            name:el.name||'', val:(el.value||'').slice(0,40), vis: el.offsetParent!==null, label:lab};
  }).filter(x => x.vis);

  const btns = Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
    .map((el,i) => ({i, tag:el.tagName, cls:(el.className||'').toString().slice(0,50),
                     text:(el.textContent||'').trim().slice(0,16), vis: el.offsetParent!==null}))
    .filter(x => x.vis && x.text && x.text.length<=16);

  // 去重按钮（按文本）
  const seen = new Set();
  const uniqBtns = btns.filter(b => { const k = b.text; if (seen.has(k)) return false; seen.add(k); return true; });

  // 各 section 标题
  const sections = Array.from(document.querySelectorAll('[class*="resume"] h3, [class*="resume"] [class*="title"], [class*="section"] [class*="title"]'))
    .map(e => (e.textContent||'').trim()).filter(t => t && t.length < 20)
    .filter((v,i,a) => a.indexOf(v)===i).slice(0, 30);

  return {url: location.href, inputs, btns: uniqBtns.slice(0,60), sections};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        d = await a.eval_json(JS)
        with io.open("output/zhilian_resume_map.json", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        print("url:", d.get("url"))
        print("\n--- sections ---")
        print(d.get("sections"))
        print("\n--- inputs (可见) ---")
        for x in d.get("inputs", []):
            print(f"  [{x['i']}] {x['tag']}/{x['type']} ph={x['ph'][:20]!r} val={x['val'][:22]!r} label={x['label'][:30]!r}")
        print("\n--- buttons ---")
        for b in d.get("btns", []):
            print(f"  {b['tag']} .{b['cls'][:26]} -> {b['text']}")
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())