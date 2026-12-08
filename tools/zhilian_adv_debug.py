"""重试保存个人优势，并捕获保存瞬间的提示/校验错误"""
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
  els.sort((a,b) => (b.querySelectorAll('*').length) - (a.querySelectorAll('*').length));
  const el = els.length ? els[els.length-1] : null;
  if (!el) return {ok:false};
  el.click();
  return {ok:true, tag:el.tagName, cls:(el.className||'').toString().slice(0,50)};
})())
"""

STATE = r"""
JSON.stringify((() => {
  const tas = Array.from(document.querySelectorAll('textarea')).filter(e=>e.offsetParent!==null);
  const radios = Array.from(document.querySelectorAll('input[type=radio]')).map(r => ({
    vis:r.offsetParent!==null, checked:r.checked,
    label:(r.closest('label') ? r.closest('label').textContent.trim().slice(0,10) : '')
  }));
  const msgs = Array.from(document.querySelectorAll('[class*="toast"],[class*="message"],[class*="error"],[class*="tip"],[class*="warning"]'))
    .map(e => (e.textContent||'').trim()).filter(t => t && t.length < 60).slice(0,8);
  const dlg = document.querySelector('.dialog-group');
  return {
    textareas: tas.map(t => ({len:t.value.length, ph:(t.placeholder||'').slice(0,20), val:t.value.slice(0,40)})),
    radios, msgs,
    dlgVisible: dlg ? dlg.offsetParent !== null : false,
    dlgText: dlg ? (dlg.textContent||'').trim().slice(0,150) : ''
  };
})())
"""

FILL = r"""
JSON.stringify((() => {
  const val = arguments[0];
  const ta = Array.from(document.querySelectorAll('textarea')).filter(e=>e.offsetParent!==null)[0];
  if (!ta) return {ok:false};
  ta.focus();
  const s = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;
  s.call(ta, val);
  ta.dispatchEvent(new Event('input',{bubbles:true}));
  ta.dispatchEvent(new Event('change',{bubbles:true}));
  ta.dispatchEvent(new Event('blur',{bubbles:true}));
  return {ok:true, len: ta.value.length};
})())
"""

SAVE = r"""
JSON.stringify((() => {
  const b = document.querySelector('button.zp-evalution-edit-btn__sure')
        || Array.from(document.querySelectorAll('button')).find(x=>/保存/.test((x.textContent||'')));
  if (!b) return {ok:false};
  const disabled = b.disabled || /disabled/.test((b.className||'').toString());
  b.click();
  return {ok:true, text:(b.textContent||'').trim(), disabled};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(9)
        await a.eval_json(CLICK.replace("arguments[0]", json.dumps("个人优势", ensure_ascii=False)))
        await a._tab.sleep(2)
        print("打开编辑:", await a.eval_json(CLICK.replace("arguments[0]", json.dumps("添加个人优势", ensure_ascii=False))))
        await a._tab.sleep(2)

        print("\n[弹窗初始状态]", json.dumps(await a.eval_json(STATE), ensure_ascii=False)[:600])

        r = await a.eval_json(FILL.replace("arguments[0]", json.dumps("测试内容 Python 后端 10 年，RAG 知识库 Top3 召回 85%。", ensure_ascii=False)))
        print("\n[填入]", r)
        await a._tab.sleep(1)
        print("[填后状态]", json.dumps(await a.eval_json(STATE), ensure_ascii=False)[:600])

        print("\n[点击保存]", await a.eval_json(SAVE))
        await a._tab.sleep(2)
        print("[保存后2s]", json.dumps(await a.eval_json(STATE), ensure_ascii=False)[:800])
        await a._tab.sleep(3)
        print("[保存后5s]", json.dumps(await a.eval_json(STATE), ensure_ascii=False)[:800])
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())