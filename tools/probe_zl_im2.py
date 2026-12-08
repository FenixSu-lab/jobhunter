"""诊断 6：直接进智联消息页，看会话列表与输入框结构（不发送）。"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.zhilian import ZhilianAdapter

DUMP_JS = r"""
JSON.stringify((() => {
  const vis = e => e && e.offsetParent !== null;
  const desc = e => ({
    tag: e.tagName,
    cls: (e.className||'').toString().slice(0,90),
    ph: e.getAttribute('placeholder') || '',
    vis: vis(e),
    text: (e.value || e.textContent || '').trim().slice(0,60)
  });
  const body = document.body.innerText || '';
  return {
    url: location.href,
    textareas: Array.from(document.querySelectorAll('textarea')).map(desc),
    editables: Array.from(document.querySelectorAll('[contenteditable="true"],[contenteditable=""]')).map(desc),
    buttons: Array.from(document.querySelectorAll('button'))
      .filter(vis).map(e => (e.textContent||'').trim()).filter(Boolean).slice(0, 60),
    iframes: Array.from(document.querySelectorAll('iframe')).map(f => f.src),
    body_head: body.slice(0, 500)
  };
})())
"""


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()

        for url in ("https://www.zhaopin.com/message/",
                    "https://www.zhaopin.com/im/",
                    "https://www.zhaopin.com/msg/"):
            print(f"\n===== try {url} =====")
            try:
                await a._tab.get(url)
            except Exception as exc:
                print("open err:", exc)
                continue
            await a._tab.sleep(5)
            dump = await a.eval_json(DUMP_JS)
            print("url:", (dump or {}).get("url"))
            print("textareas:", json.dumps((dump or {}).get("textareas"), ensure_ascii=False))
            print("editables:", json.dumps((dump or {}).get("editables"), ensure_ascii=False))
            print("buttons:", json.dumps((dump or {}).get("buttons"), ensure_ascii=False))
            print("head:", ((dump or {}).get("body_head") or "")[:300].replace("\n", " | "))
            if (dump or {}).get("textareas") or (dump or {}).get("editables"):
                print(">>> 找到输入框，停止")
                break

        # 如果还没找到，回首页点「消息」
        print("\n===== click 消息 entry =====")
        await a._tab.get("https://www.zhaopin.com")
        await a._tab.sleep(4)
        r = await a.eval_json(
            "JSON.stringify((() => {"
            "const vis = e => e.offsetParent !== null;"
            "const a = Array.from(document.querySelectorAll('a,div,span'))"
            "  .filter(vis).find(x => /^消息/.test((x.textContent||'').trim()) && (x.textContent||'').trim().length <= 6);"
            "if (!a) return {ok:false}; a.click(); return {ok:true, tag:a.tagName, cls:(a.className||'').toString()};"
            "})())"
        )
        print("click:", r)
        await a._tab.sleep(6)
        dump = await a.eval_json(DUMP_JS)
        print("url:", (dump or {}).get("url"))
        print("textareas:", json.dumps((dump or {}).get("textareas"), ensure_ascii=False))
        print("editables:", json.dumps((dump or {}).get("editables"), ensure_ascii=False))
        print("buttons:", json.dumps((dump or {}).get("buttons"), ensure_ascii=False))
        print("head:", ((dump or {}).get("body_head") or "")[:400].replace("\n", " | "))

        try:
            print("\nTABS:", [t.target.url for t in a._browser.tabs])
        except Exception as exc:
            print("tabs err:", exc)

        await a._tab.sleep(2)
    finally:
        await a.close()


asyncio.run(main())
