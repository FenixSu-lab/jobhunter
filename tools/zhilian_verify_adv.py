"""重新加载智联简历页，验证个人优势是否真的保存成功"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

CHECK = r"""
JSON.stringify((() => {
  const t = document.body.innerText || '';
  const i = t.indexOf('个人优势');
  // 找个人优势区块附近文本
  const seg = i >= 0 ? t.slice(i, i + 600) : '';
  return {
    url: location.href,
    found: t.indexOf('飞书 AI 先锋训练营一等奖') >= 0,
    found2: t.indexOf('Python 后端编写 10 年') >= 0,
    segment: seg,
    toasts: Array.from(document.querySelectorAll('[class*="toast"],[class*="message"],[class*="tip"]'))
      .map(e => (e.textContent||'').trim()).filter(Boolean).slice(0,5)
  };
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        d = await a.eval_json(CHECK)
        print("found(一等奖):", d.get("found"))
        print("found2(Python后端10年):", d.get("found2"))
        print("toasts:", d.get("toasts"))
        print("\n--- 个人优势区块 ---")
        print((d.get("segment") or "")[:500])
        with io.open("output/zhilian_adv_verify.txt", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())