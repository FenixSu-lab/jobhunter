"""再次探索：点击『添加个人优势』后，dump dialog-group 的完整内部结构"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

CLICK = r"""
JSON.stringify((() => {
  const t = arguments[0];
  const els = Array.from(document.querySelectorAll('a,button,div,span'))
    .filter(e => (e.textContent||'').trim() === t);
  // 取最深的那个（最可能是按钮本身）
  els.sort((a,b) => (b.querySelectorAll('*').length) - (a.querySelectorAll('*').length));
  const el = els.length ? els[els.length-1] : null;
  if (!el) return {ok:false};
  el.click();
  return {ok:true, tag:el.tagName, cls:(el.className||'').toString().slice(0,60)};
})())
"""

DUMP = r"""
JSON.stringify((() => {
  const dlg = document.querySelector('.dialog-group');
  const allInputs = Array.from(document.querySelectorAll('input,textarea,[contenteditable="true"]'))
    .map((e,i) => ({i, tag:e.tagName, type:e.type||'', ph:e.placeholder||'',
                    val:(e.value||'').slice(0,40), vis:e.offsetParent!==null,
                    cls:(e.className||'').toString().slice(0,60),
                    maxlen: e.getAttribute('maxlength')||''}));
  const btns = Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
    .filter(e => e.offsetParent !== null)
    .map(e => ({tag:e.tagName, text:(e.textContent||'').trim().slice(0,12),
                cls:(e.className||'').toString().slice(0,40)}))
    .filter(b => /保存|确定|取消|提交|添加/.test(b.text));
  return {
    dlgExists: !!dlg,
    dlgHtml: dlg ? dlg.innerHTML.slice(0, 1200) : '',
    dlgText: dlg ? (dlg.textContent||'').trim().slice(0,300) : '',
    allInputs,
    btns
  };
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(9)
        # 点个人优势导航
        await a.eval_json(CLICK.replace("arguments[0]", json.dumps("个人优势", ensure_ascii=False)))
        await a._tab.sleep(2)
        # 点添加
        r = await a.eval_json(CLICK.replace("arguments[0]", json.dumps("添加个人优势", ensure_ascii=False)))
        print("点击添加:", r)
        await a._tab.sleep(4)
        d = await a.eval_json(DUMP)
        print("dlgExists:", d.get("dlgExists"))
        print("dlgText:", (d.get("dlgText") or "")[:200])
        print("\n所有 input/textarea:")
        for x in (d.get("allInputs") or []):
            print(f"  [{x['i']}] {x['tag']}/{x['type']} vis={x['vis']} ph={x['ph'][:20]!r} cls={x['cls'][:40]} maxlen={x['maxlen']}")
        print("\n保存类按钮:")
        for b in (d.get("btns") or []):
            print(f"  {b['tag']} .{b['cls'][:30]} -> {b['text']}")
        with io.open("output/zhilian_adv_modal2.json", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())