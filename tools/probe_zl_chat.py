"""诊断脚本：打开智联职位 -> 点「先聊一聊/继续沟通」-> 打印聊天界面的真实 DOM 结构。

只读诊断，不会发送任何消息。
"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.platforms.zhilian import ZhilianAdapter

ACT_JS = r"""
JSON.stringify((() => {
  const vis = e => e.offsetParent !== null;
  const pick = re => Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
    .filter(vis).find(x => re.test((x.textContent||'').trim()));
  const cont = pick(/^继续沟通$|^继续聊$/);
  if (cont) return {ok:true, kind:'already_chat', label:(cont.textContent||'').trim()};
  const apply = pick(/^(立即投递|投递简历|立即申请|投递)$/);
  if (apply) return {ok:true, kind:'apply', label:(apply.textContent||'').trim()};
  const chat = pick(/先聊一聊|聊一聊|立即沟通|开始沟通/);
  if (chat) return {ok:true, kind:'chat', label:(chat.textContent||'').trim()};
  return {ok:false, kind:'none'};
})())
"""

CLICK_JS = r"""
JSON.stringify((() => {
  const vis = e => e.offsetParent !== null;
  const pick = re => Array.from(document.querySelectorAll('button,a,div[class*="btn"],span[class*="btn"]'))
    .filter(vis).find(x => re.test((x.textContent||'').trim()));
  const b = pick(/先聊一聊|聊一聊|立即沟通|开始沟通|继续沟通|继续聊/);
  if (!b) return {ok:false};
  b.click();
  return {ok:true, label:(b.textContent||'').trim()};
})())
"""

DUMP_JS = r"""
JSON.stringify((() => {
  const vis = e => e && e.offsetParent !== null;
  const desc = e => ({
    tag: e.tagName, cls: (e.className||'').toString().slice(0,80),
    ph: e.getAttribute('placeholder') || '',
    vis: vis(e),
    text: (e.value || e.textContent || '').trim().slice(0,40)
  });
  return {
    url: location.href,
    textareas: Array.from(document.querySelectorAll('textarea')).map(desc),
    editables: Array.from(document.querySelectorAll('[contenteditable="true"]')).map(desc),
    inputs: Array.from(document.querySelectorAll('input')).map(desc).slice(0, 15),
    buttons: Array.from(document.querySelectorAll('button'))
      .filter(vis).map(e => (e.textContent||'').trim()).filter(Boolean).slice(0, 50),
    iframes: Array.from(document.querySelectorAll('iframe')).map(f => f.src),
    body: (document.body.innerText || '').slice(0, 800)
  };
})())
"""


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        login = await a.ensure_login()
        print("login:", login.ok, login.detail)

        url = a._search_url("AI应用开发", "653")
        await a._tab.get(url)
        n = await a._wait_cards_ready(30)
        print("cards:", n)

        cards = await a.eval_json(
            "JSON.stringify(Array.from(document.querySelectorAll('.job-card')).map((c, i) => {"
            "  const t = c.querySelector('.vue-clamp__text');"
            "  const co = c.querySelector('.job-card__company-name');"
            "  const s = c.querySelector('.job-card__salary');"
            "  return {i, title: t ? (t.textContent||'').trim() : '',"
            "          company: co ? (co.textContent||'').trim() : '',"
            "          salary: s ? (s.textContent||'').trim() : ''};"
            "}))"
        )
        print("\n===== CARDS =====")
        for c in cards or []:
            print(f"  [{c['i']:2d}] {c['title'][:32]} | {c['company'][:20]} | {c['salary']}")

        idx = -1
        for c in cards or []:
            if "AI" in (c["title"] or "") or "应用开发" in (c["title"] or ""):
                idx = c["i"]
                print("pick:", idx, c["title"])
                break
        if idx < 0 and cards:
            idx = 0
            print("fallback pick: 0", cards[0]["title"])
        if idx < 0:
            print("no card")
            return

        await a._click_card(idx)
        await a._tab.sleep(3)
        panel = await a._read_panel()
        print("panel title:", (panel or {}).get("title"))

        act = await a.eval_json(ACT_JS)
        print("action:", act)

        clicked = await a.eval_json(CLICK_JS)
        print("clicked:", clicked)
        await a._tab.sleep(5)

        dump = await a.eval_json(DUMP_JS)
        print("\n===== DOM AFTER CLICK =====")
        print(json.dumps(dump, ensure_ascii=False, indent=1))

        try:
            print("\nTABS:", [t.target.url for t in a._browser.tabs])
        except Exception as exc:
            print("tabs err:", exc)

        await a._tab.sleep(2)
    finally:
        await a.close()


asyncio.run(main())
