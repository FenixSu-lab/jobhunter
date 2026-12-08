"""诊断：点击沟通后，聊天区的完整结构（找发送按钮 + 校验消息气泡）"""
import asyncio
import json
import os
import sys
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

PROBE = r"""
JSON.stringify((() => {
  const area = document.querySelector('textarea.input-area') ||
               document.querySelector('textarea');
  const info = {hasArea: !!area, areaVisible: area ? area.offsetParent!==null : false};

  // 聊天区容器
  const chatBox = document.querySelector('.chat-box, .chat-conversation, [class*="chat"]');
  info.chatBoxCls = chatBox ? (chatBox.className||'').toString().slice(0,60) : null;

  // 发送按钮：找 input-area 的兄弟/父级容器内的按钮
  const scope = area ? (area.closest('div[class*="chat"], .chat-box, [class*="footer"], [class*="input"]') || area.parentElement.parentElement) : document;
  info.scopeBtns = Array.from(scope.querySelectorAll('button,a,div[class*="btn"],span[class*="send"],i'))
    .map(b => ({tag:b.tagName, cls:(b.className||'').toString().slice(0,60),
                text:(b.textContent||'').trim().slice(0,15),
                vis: b.offsetParent!==null}))
    .filter(b => b.vis)
    .slice(0, 20);

  // 消息气泡（用于校验是否发送成功）
  info.bubbles = Array.from(document.querySelectorAll('[class*="message"], [class*="bubble"], [class*="chat-item"]'))
    .map(n => (n.textContent||'').trim().slice(0,50))
    .filter(t => t.length > 0)
    .slice(-5);

  return info;
})())
"""

async def main():
    b = await nodriver.start(user_data_dir=PROFILE_DIR, headless=False)
    tab = await b.get("https://www.zhipin.com/web/geek/jobs?query=AI&city=101210100")
    await tab.sleep(8)

    raw = await tab.evaluate(r"""JSON.stringify((() => {
      const a = document.querySelector('.job-card-box a[href*="/job_detail/"]');
      return a ? a.getAttribute('href') : null;})())""")
    if isinstance(raw, list) and raw: raw = raw[0]
    href = json.loads(raw) if isinstance(raw, str) else None
    if not href: print("no link"); return
    if href.startswith("/"): href = "https://www.zhipin.com" + href
    await tab.get(href)
    await tab.sleep(6)

    await tab.evaluate(r"""JSON.stringify((() => {
      const b = Array.from(document.querySelectorAll('a,button'))
        .find(x => /立即沟通|继续沟通/.test((x.textContent||'').trim()));
      if (b) b.click(); return true;})())""")
    await tab.sleep(5)

    raw = await tab.evaluate(PROBE)
    if isinstance(raw, list) and raw: raw = raw[0]
    info = json.loads(raw) if isinstance(raw, str) else None
    out = os.path.join(BASE_DIR, "output", "diag_chat_dom.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    print("written:", out)
    print("hasArea:", (info or {}).get("hasArea"))
    print("chatBoxCls:", (info or {}).get("chatBoxCls"))
    print("\nscope 容器内可见元素:")
    for e in (info or {}).get("scopeBtns", []):
        print("  ", e["tag"], "|", e["cls"], "|", e["text"])
    print("\n现有消息气泡:")
    for x in (info or {}).get("bubbles", []):
        print("  ", x)
    await tab.sleep(2)

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())