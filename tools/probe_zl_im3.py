"""诊断 7：在智联 IM 页点开一个已有会话，定位输入框与发送按钮（不发送）。"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.zhilian import ZhilianAdapter

IM_URL = "https://i.zhaopin.com/im?refcode=4017"

LIST_JS = r"""
JSON.stringify((() => {
  const vis = e => e && e.offsetParent !== null;
  const items = Array.from(document.querySelectorAll(
    '[class*="conversation"],[class*="session"],[class*="chat-item"],[class*="contact"],[class*="list-item"]'
  )).filter(vis).slice(0, 30).map((e, i) => ({
    i,
    cls: (e.className||'').toString().slice(0, 60),
    text: (e.textContent||'').trim().slice(0, 60)
  })).filter(x => x.text);
  return items;
})())
"""

DUMP_JS = r"""
JSON.stringify((() => {
  const vis = e => e && e.offsetParent !== null;
  const desc = e => ({
    tag: e.tagName,
    cls: (e.className||'').toString().slice(0,90),
    ph: e.getAttribute('placeholder') || '',
    vis: vis(e),
    text: (e.value || e.textContent || '').trim().slice(0,50)
  });
  return {
    url: location.href,
    textareas: Array.from(document.querySelectorAll('textarea')).map(desc),
    editables: Array.from(document.querySelectorAll('[contenteditable="true"],[contenteditable=""]')).map(desc),
    buttons: Array.from(document.querySelectorAll('button'))
      .filter(vis).map(e => (e.textContent||'').trim()).filter(Boolean).slice(0, 60),
    send_like: Array.from(document.querySelectorAll('button,a,span,div'))
      .filter(vis).map(e => (e.textContent||'').trim())
      .filter(t => t && t.length <= 6 && /发送|send|回复/.test(t)).slice(0, 20),
    iframes: Array.from(document.querySelectorAll('iframe')).map(f => f.src),
    body_tail: (document.body.innerText || '').slice(-500)
  };
})())
"""


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()
        await a._tab.get(IM_URL)
        await a._tab.sleep(6)
        print("url:", await a._tab.evaluate("location.href"))

        items = await a.eval_json(LIST_JS)
        print("\n===== 会话项 =====")
        print(json.dumps(items, ensure_ascii=False, indent=1)[:2000])

        # 点开包含博煜/安硕的会话
        r = await a.eval_json(
            "JSON.stringify((() => {"
            "const vis = e => e && e.offsetParent !== null;"
            "const nodes = Array.from(document.querySelectorAll('[class*=\"conversation\"],[class*=\"session\"],[class*=\"chat-item\"],[class*=\"contact\"],[class*=\"list-item\"]'))"
            "  .filter(vis).filter(e => /博煜|安硕/.test(e.textContent||''));"
            "if (!nodes.length) return {ok:false};"
            "const n = nodes[nodes.length-1]; n.click();"
            "return {ok:true, text:(n.textContent||'').trim().slice(0,50), cls:(n.className||'').toString().slice(0,60)};"
            "})())"
        )
        print("\nclick conversation:", r)
        await a._tab.sleep(5)

        dump = await a.eval_json(DUMP_JS)
        print("\n===== AFTER OPEN =====")
        print(json.dumps(dump, ensure_ascii=False, indent=1))

        try:
            print("\nTABS:", [t.target.url for t in a._browser.tabs])
        except Exception as exc:
            print("tabs err:", exc)
    finally:
        await a.close()


asyncio.run(main())
