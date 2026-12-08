"""查找个人优势的删除入口（智联升级后只允许删除/新增，不允许编辑）"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter

PROBE = r"""
JSON.stringify((() => {
  const title = Array.from(document.querySelectorAll('*'))
    .find(e => e.children.length === 0 && (e.textContent||'').trim() === '个人优势');
  if (title) title.scrollIntoView({block:'center'});
  const blk = document.querySelector('.zp-evalution-title') || (title && title.parentElement);
  if (blk) ['mouseenter','mouseover','mousemove'].forEach(t => blk.dispatchEvent(new MouseEvent(t,{bubbles:true})));

  const near = blk ? blk.parentElement : document.body;
  const els = Array.from(near.querySelectorAll('*'))
    .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,60),
                text:(e.textContent||'').trim().slice(0,10), vis:e.offsetParent!==null}))
    .filter(x => x.text === '删除' || x.text === '编辑' || /delete|remove/i.test(x.cls));
  return {entries: els, blkHtml: blk ? blk.outerHTML.slice(0,600) : ''};
})())
"""


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a._tab.get("https://i.zhaopin.com/resume/")
        await a._tab.sleep(10)
        d = await a.eval_json(PROBE)
        print("入口元素:")
        for x in d.get("entries") or []:
            print(f"  {x['tag']} .{x['cls'][:45]} text={x['text']!r} vis={x['vis']}")
        print("\n标题区 HTML:")
        print((d.get("blkHtml") or "")[:600])
    finally:
        await a.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())