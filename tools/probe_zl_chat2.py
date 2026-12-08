"""诊断 2：点「先聊聊」，看智联聊天面板的真实结构。

只读诊断，不发送消息。
"""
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
    tag: e.tagName, cls: (e.className||'').toString().slice(0,100),
    ph: e.getAttribute('placeholder') || '',
    vis: vis(e),
    text: (e.value || e.textContent || '').trim().slice(0,60)
  });
  const modals = Array.from(document.querySelectorAll(
    '[class*="modal"],[class*="dialog"],[class*="drawer"],[class*="chat"],[class*="im-"]'
  )).slice(0, 30).map(e => ({
    cls: (e.className||'').toString().slice(0,90),
    vis: vis(e),
    text: (e.textContent||'').trim().slice(0,80)
  }));
  const body = document.body.innerText || '';
  return {
    url: location.href,
    textareas: Array.from(document.querySelectorAll('textarea')).map(desc),
    editables: Array.from(document.querySelectorAll('[contenteditable="true"],[contenteditable=""]')).map(desc),
    inputs: Array.from(document.querySelectorAll('input')).map(desc).filter(x => x.vis).slice(0, 15),
    buttons: Array.from(document.querySelectorAll('button'))
      .filter(vis).map(e => (e.textContent||'').trim()).filter(Boolean).slice(0, 60),
    all_clickable_text: Array.from(document.querySelectorAll('button,a,span,div'))
      .filter(vis).map(e => (e.textContent||'').trim())
      .filter(t => t && t.length <= 8 && /发送|聊|投递|沟通|确定|关闭/.test(t))
      .slice(0, 40),
    iframes: Array.from(document.querySelectorAll('iframe')).map(f => f.src),
    modals,
    body_tail: body.slice(-600)
  };
})())
"""


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        login = await a.ensure_login()
        print("login:", login.ok)

        await a._tab.get(a._search_url("AI应用开发", "653"))
        n = await a._wait_cards_ready(30)
        print("cards:", n)

        # 选一个有「先聊聊」的卡片：先点第 18 个（技术开发工程师），不行就遍历
        target_idx = None
        for i in range(min(n, 20)):
            await a._click_card(i)
            await a._tab.sleep(1.5)
            panel = await a._read_panel()
            if not panel or not panel.get("ok"):
                continue
            labels = await a.eval_json(
                "JSON.stringify(Array.from(document.querySelectorAll('button,a,div[class*=\"btn\"],span[class*=\"btn\"]'))"
                ".filter(e => e.offsetParent !== null).map(e => (e.textContent||'').trim())"
                ".filter(t => /投递|聊聊|沟通|聊一聊/.test(t)))"
            )
            print(f"  [{i}] {panel.get('title','')[:26]} -> {labels}")
            if labels and any("先聊聊" in x or "聊一聊" in x for x in labels):
                target_idx = i
                break

        if target_idx is None:
            print("未找到带「先聊聊」的岗位")
            return

        print("target:", target_idx)

        clicked = await a.eval_json(
            "JSON.stringify((() => {"
            "const vis = e => e.offsetParent !== null;"
            "const b = Array.from(document.querySelectorAll('button,a,div[class*=\"btn\"],span[class*=\"btn\"]'))"
            "  .filter(vis).find(x => /^(先聊聊|聊一聊|立即沟通|开始沟通)$/.test((x.textContent||'').trim()));"
            "if (!b) return {ok:false}; b.click(); return {ok:true, label:(b.textContent||'').trim()};"
            "})())"
        )
        print("clicked:", clicked)
        await a._tab.sleep(6)

        dump = await a.eval_json(DUMP_JS)
        print("\n===== DOM AFTER 先聊聊 =====")
        print(json.dumps(dump, ensure_ascii=False, indent=1))

        try:
            print("\nTABS:", [t.target.url for t in a._browser.tabs])
        except Exception as exc:
            print("tabs err:", exc)

        await a._tab.sleep(2)
    finally:
        await a.close()


asyncio.run(main())
