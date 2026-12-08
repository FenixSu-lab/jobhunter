"""dump「编辑个人优势」弹窗内所有可见按钮与文本框"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

OPEN_EDIT = r"""
JSON.stringify((() => {
  const title = Array.from(document.querySelectorAll('*'))
    .find(e => e.children.length === 0 && (e.textContent||'').trim() === '个人优势');
  if (title) title.scrollIntoView({block:'center'});
  const blk = document.querySelector('.zp-evalution-title') || (title && title.parentElement);
  if (blk) ['mouseenter','mouseover','mousemove'].forEach(t => blk.dispatchEvent(new MouseEvent(t,{bubbles:true})));
  const ed = document.querySelector('.zp-evalution-edit-text') || document.querySelector('.zp-evalution-edit-icon');
  if (!ed) return {ok:false};
  ed.click();
  return {ok:true};
})())
"""

DUMP = r"""
JSON.stringify((() => {
  const vis = e => e.offsetParent !== null;
  const btns = Array.from(document.querySelectorAll('button,[class*="btn"],a'))
    .filter(vis)
    .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,60),
                text:(e.textContent||'').trim().slice(0,14)}))
    .filter(b => b.text && b.text.length <= 14);
  const seen = new Set();
  const uniq = btns.filter(b => { if (seen.has(b.text)) return false; seen.add(b.text); return true; });
  const tas = Array.from(document.querySelectorAll('textarea')).filter(vis)
    .map(t => ({len:t.value.length, val:t.value.slice(0,60), ph:(t.placeholder||'').slice(0,20),
                cls:(t.className||'').toString().slice(0,40)}));
  const dlg = document.querySelector('[class*="dialog"]');
  return {
    textareas: tas,
    buttons: uniq.slice(0, 40),
    dialogHtmlHead: dlg ? dlg.innerHTML.slice(0, 500) : '',
    dialogVisible: dlg ? vis(dlg) : false
  };
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        print("点击编辑:", await a.eval_json(OPEN_EDIT))
        await a._tab.sleep(3)
        d = await a.eval_json(DUMP)
        print("\n可见 textarea:", d.get("textareas"))
        print("\n可见按钮:")
        for b in d.get("buttons") or []:
            print(f"  {b['tag']} .{b['cls'][:40]} -> {b['text']}")
        with io.open("output/zhilian_edit_dlg.json", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())