"""诊断 5：进入已有会话的消息页，找自定义消息的输入框（不发送）。

选已聊过的岗位（博煜），点「继续沟通」只是打开已有会话，不会产生新投递。
"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.base import JobPosting
from jobhunter.platforms.zhilian import ZhilianAdapter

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
  const body = document.body.innerText || '';
  return {
    url: location.href,
    textareas: Array.from(document.querySelectorAll('textarea')).map(desc),
    editables: Array.from(document.querySelectorAll('[contenteditable="true"],[contenteditable=""]')).map(desc),
    inputs: Array.from(document.querySelectorAll('input')).map(desc).filter(x => x.vis).slice(0, 12),
    buttons: Array.from(document.querySelectorAll('button'))
      .filter(vis).map(e => (e.textContent||'').trim()).filter(Boolean).slice(0, 50),
    send_like: Array.from(document.querySelectorAll('button,a,span,div'))
      .filter(vis).map(e => (e.textContent||'').trim())
      .filter(t => t && t.length <= 8 && /发送|send|回复/.test(t)).slice(0, 20),
    iframes: Array.from(document.querySelectorAll('iframe')).map(f => f.src),
    body_head: body.slice(0, 400),
    body_tail: body.slice(-400)
  };
})())
"""


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()
        job = JobPosting(
            platform="zhilian",
            job_id="probe:boyu",
            title="AI agent应用开发",
            company="杭州博煜智行科技有限公司",
            city="杭州",
            raw={},
        )
        info = await a.locate_direct(job)
        print("locate:", info.get("ok"), info.get("keyword"), info.get("idx"))
        if not info.get("ok"):
            print(info)
            return

        panel = info.get("panel") or {}
        print("panel:", panel.get("title"), "|", panel.get("company"))

        clicked = await a.eval_json(
            "JSON.stringify((() => {"
            "const vis = e => e.offsetParent !== null;"
            "const b = Array.from(document.querySelectorAll('button,a,div[class*=\"btn\"],span[class*=\"btn\"]'))"
            "  .filter(vis).find(x => /^(继续沟通|继续聊)$/.test((x.textContent||'').trim()));"
            "if (!b) return {ok:false}; b.click(); return {ok:true, label:(b.textContent||'').trim()};"
            "})())"
        )
        print("clicked 继续沟通:", clicked)
        await a._tab.sleep(5)

        dump = await a.eval_json(DUMP_JS)
        print("\n===== IM PAGE =====")
        print(json.dumps(dump, ensure_ascii=False, indent=1))

        try:
            print("\nTABS:", [t.target.url for t in a._browser.tabs])
        except Exception as exc:
            print("tabs err:", exc)

        await a._tab.sleep(2)
    finally:
        await a.close()


asyncio.run(main())
