"""定位「个人优势」已存在内容时的编辑入口"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

PROBE = r"""
JSON.stringify((() => {
  // 找到"个人优势"标题所在容器
  const titles = Array.from(document.querySelectorAll('*')).filter(e =>
    e.children.length === 0 && (e.textContent||'').trim() === '个人优势');
  const block = titles.length ? titles[0].closest('div[class*="evalution"], section, div') : null;
  const scope = block || document.body;

  const edits = Array.from(scope.querySelectorAll('*'))
    .filter(e => /edit|编辑|修改/i.test(((e.className||'').toString() + (e.getAttribute('title')||'') + (e.getAttribute('aria-label')||''))))
    .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,70),
                text:(e.textContent||'').trim().slice(0,12), vis:e.offsetParent!==null}))
    .slice(0, 15);

  const allText = Array.from(scope.querySelectorAll('a,button,span,div'))
    .filter(e => e.offsetParent !== null && /编辑|修改/.test((e.textContent||'').trim()))
    .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,60),
                text:(e.textContent||'').trim().slice(0,10)}))
    .slice(0, 10);

  return {
    blockFound: !!block,
    blockCls: block ? (block.className||'').toString().slice(0,60) : '',
    blockText: block ? (block.textContent||'').trim().slice(0,120) : '',
    editLike: edits,
    editByText: allText
  };
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        d = await a.eval_json(PROBE)
        print("blockFound:", d.get("blockFound"), "| cls:", d.get("blockCls"))
        print("blockText:", (d.get("blockText") or "")[:120])
        print("\nclass/title 含 edit 的元素:")
        for x in d.get("editLike") or []:
            print(f"  {x['tag']} .{x['cls'][:50]} text={x['text']!r} vis={x['vis']}")
        print("\n文本含 编辑/修改 的元素:")
        for x in d.get("editByText") or []:
            print(f"  {x['tag']} .{x['cls'][:50]} -> {x['text']}")
        with io.open("output/zhilian_edit_entry.json", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())