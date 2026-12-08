"""验证新greet 流程：填消息 → 点发送 → 校验消息气泡是否出现"""
import asyncio
import json
import os
import sys
import nodriver

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE_DIR, "_userdata")

TEST_MSG = "看了JD里MES集成这块，我做过ERP、MES、PLM、CRM五个系统的数据打通，这个方向我有把握，方便聊下吗"

# 发送按钮：不限标签，找文本为"发送"的可见可点击元素
FILL_JS = r"""
JSON.stringify((() => {
  const msg = arguments[0];
  const area = document.querySelector('textarea.input-area') || document.querySelector('textarea');
  if (!area) return {ok:false, err:'no textarea'};
  area.focus();
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
  setter.call(area, msg);
  area.dispatchEvent(new Event('input', {bubbles:true}));
  area.dispatchEvent(new KeyboardEvent('keyup', {bubbles:true}));
  return {ok:true, value: area.value, len: area.value.length};
})())
"""

SEND_JS = r"""
JSON.stringify((() => {
  // 找所有可能可点击的"发送"元素（不限标签）
  const cands = Array.from(document.querySelectorAll('*')).filter(e => {
    const t = (e.textContent||'').trim();
    const vis = e.offsetParent !== null;
    return vis && t === '发送';
  });
  // 取最短文本的那个（最可能是按钮本身而非容器）
  if (!cands.length) return {ok:false, err:'no send btn', found: 0};
  cands.sort((a,b) => (a.textContent||'').length - (b.textContent||'').length);
  const btn = cands[0];
  btn.click();
  return {ok:true, tag: btn.tagName, cls:(btn.className||'').toString().slice(0,60)};
})())
"""

VERIFY_JS = r"""
JSON.stringify((() => {
  const area = document.querySelector('textarea.input-area') || document.querySelector('textarea');
  const areaVal = area ? area.value : null;
  // 收集消息气泡文本
  const msgs = Array.from(document.querySelectorAll('[class*="message"], [class*="bubble"], .chat-record, [class*="chat-record"]'))
    .map(n => (n.textContent||'').trim())
    .filter(t => t.length > 4);
  return {areaCleared: !areaVal || areaVal.length===0, msgs: msgs.slice(-6)};
})())
"""

async def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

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
    print("职位:", await tab.evaluate("document.title"))

    # 点沟通
    await tab.evaluate(r"""JSON.stringify((() => {
      const b = Array.from(document.querySelectorAll('a,button'))
        .find(x => /立即沟通|继续沟通/.test((x.textContent||'').trim()));
      if (b) b.click(); return true;})())""")
    await tab.sleep(5)

    # 1) 填消息
    msg_literal = json.dumps(TEST_MSG, ensure_ascii=False)
    r1 = await tab.evaluate(FILL_JS.replace("arguments[0]", msg_literal))
    if isinstance(r1, list) and r1: r1 = r1[0]
    fill = json.loads(r1) if isinstance(r1, str) else None
    print("填充结果:", fill)

    if not (fill and fill.get("ok")):
        print("[FAIL] 填充失败"); return

    # 2) 点发送
    r2 = await tab.evaluate(SEND_JS)
    if isinstance(r2, list) and r2: r2 = r2[0]
    send = json.loads(r2) if isinstance(r2, str) else None
    print("发送结果:", send)

    if not (send and send.get("ok")):
        print("[FAIL] 发送失败"); return

    # 3) 校验
    await tab.sleep(3)
    r3 = await tab.evaluate(VERIFY_JS)
    if isinstance(r3, list) and r3: r3 = r3[0]
    ver = json.loads(r3) if isinstance(r3, str) else None
    print("\n校验:")
    print("  输入框已清空:", ver.get("areaCleared"))
    print("  最近消息:")
    for m in ver.get("msgs", []):
        print("   ", m[:80])

    # 判断是否真的送达：消息文本出现在气泡里
    key = TEST_MSG[:15]
    delivered = any(key in m for m in ver.get("msgs", []))
    print(f"\n>>> 送达判定: {'成功' if delivered else '未确认'}")

if __name__ == "__main__":
    asyncio.run(main())