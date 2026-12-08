"""探索智联「个人优势」编辑弹窗结构"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

CLICK_TEXT = r"""
JSON.stringify((() => {
  const t = arguments[0];
  const els = Array.from(document.querySelectorAll('a,button,div[class*="btn"],span[class*="btn"],div[class*="add"],span'))
    .filter(e => e.offsetParent !== null)
    .filter(e => (e.textContent||'').trim() === t || (e.textContent||'').trim().indexOf(t) === 0);
  if (!els.length) return {ok:false, n:0};
  els[0].click();
  return {ok:true, tag: els[0].tagName, cls:(els[0].className||'').toString().slice(0,60)};
})())
"""

DUMP = r"""
JSON.stringify((() => {
  const modal = document.querySelector('[class*="modal"], [class*="dialog"], [class*="popup"], [class*="drawer"]')
             || document.body;
  const inputs = Array.from(modal.querySelectorAll('input,textarea,[contenteditable="true"]'))
    .filter(e => e.offsetParent !== null)
    .map((e,i) => ({i, tag:e.tagName, type:e.type||'', ph:e.placeholder||'',
                    val:(e.value||'').slice(0,50), ed:e.isContentEditable?true:false,
                    cls:(e.className||'').toString().slice(0,50)}));
  const btns = Array.from(modal.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
    .filter(e => e.offsetParent !== null)
    .map(e => ({tag:e.tagName, text:(e.textContent||'').trim().slice(0,14),
                cls:(e.className||'').toString().slice(0,50)}))
    .filter(b => b.text && b.text.length<=14);
  const seen=new Set();
  return {url:location.href, modalFound: modal !== document.body,
          modalCls:(modal.className||'').toString().slice(0,60),
          modalText:(modal.textContent||'').trim().slice(0,200),
          inputs, btns: btns.filter(b=>{const k=b.text;if(seen.has(k))return false;seen.add(k);return true;}).slice(0,25)};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(9)

        # 1) 点左侧导航「个人优势」
        r = await a.eval_json(CLICK_TEXT.replace("arguments[0]", json.dumps("个人优势", ensure_ascii=False)))
        print("[导航] 点『个人优势』:", r)
        await a._tab.sleep(3)
        d1 = await a.eval_json(DUMP)
        print("\n[点导航后] modalFound:", d1.get("modalFound"), "modalCls:", d1.get("modalCls"))
        print("  modalText:", (d1.get("modalText") or "")[:120])
        for x in (d1.get("inputs") or []):
            print(f"   input[{x['i']}] {x['tag']}/{x['type']} ph={x['ph'][:20]!r} cls={x['cls'][:24]}")
        for b in (d1.get("btns") or [])[:12]:
            print(f"   btn {b['tag']} .{b['cls'][:24]} -> {b['text']}")

        # 2) 点「添加个人优势」/「编辑」
        for label in ("添加个人优势", "编辑"):
            r2 = await a.eval_json(CLICK_TEXT.replace("arguments[0]", json.dumps(label, ensure_ascii=False)))
            if r2 and r2.get("ok"):
                print(f"\n[点击] {label}:", r2)
                await a._tab.sleep(3)
                d2 = await a.eval_json(DUMP)
                print("  modalFound:", d2.get("modalFound"), "modalCls:", d2.get("modalCls"))
                for x in (d2.get("inputs") or []):
                    print(f"   input[{x['i']}] {x['tag']}/{x['type']} ph={x['ph'][:24]!r} val={x['val'][:24]!r} cls={x['cls'][:24]}")
                for b in (d2.get("btns") or [])[:12]:
                    print(f"   btn {b['tag']} .{b['cls'][:24]} -> {b['text']}")
                with io.open("output/zhilian_advantage_modal.json", "w", encoding="utf-8") as f:
                    json.dump(d2, f, ensure_ascii=False, indent=1)
                break
        else:
            print("\n[!] 没找到『添加个人优势』按钮")
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())