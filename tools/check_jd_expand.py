"""实测：BOSS 详情页 JD 是否被折叠/截断，以及是否有更完整的容器"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nodriver
from jobhunter.core.db import get_conn
from jobhunter.platforms.boss import PROFILE_DIR, BossZhipinAdapter

PROBE = r"""
JSON.stringify((() => {
  const secs = Array.from(document.querySelectorAll('.job-sec-text'));
  const expandBtns = Array.from(document.querySelectorAll('a,button,span,div'))
    .filter(e => e.offsetParent !== null)
    .filter(e => /展开|查看更多|查看全部|收起/.test((e.textContent||'').trim()))
    .map(e => ({tag:e.tagName, cls:(e.className||'').toString().slice(0,60),
                text:(e.textContent||'').trim().slice(0,12)}));
  return {
    url: location.href,
    secCount: secs.length,
    secLens: secs.map(s => (s.textContent||'').trim().length),
    secs: secs.map(s => (s.textContent||'').trim().slice(0, 80)),
    expandBtns,
    bodyLen: (document.body.innerText||'').length,
  };
})())
"""

async def main():
    # 取剧点的 URL
    with get_conn() as c, c.cursor() as cur:
        cur.execute("SELECT id,title,company,url,CHAR_LENGTH(jd_text) L FROM jh_jobs "
                    "WHERE company LIKE %s AND url<>'' ORDER BY id LIMIT 1", ('%剧点%',))
        row = cur.fetchone()
    if not row:
        print("no url"); return
    print("目标:", row["id"], row["title"], row["company"], "db_jd_len=", row["L"])
    print("url:", row["url"])

    a = BossZhipinAdapter()
    await a.launch()
    try:
        await a._tab.get(row["url"])
        await a._tab.sleep(6)
        r1 = await a.eval_json(PROBE)
        print("\n--- 展开前 ---")
        print("secCount:", r1.get("secCount"), "secLens:", r1.get("secLens"))
        print("expandBtns:", json.dumps(r1.get("expandBtns"), ensure_ascii=False))
        print("bodyLen:", r1.get("bodyLen"))

        # 点击所有"展开/查看更多"
        if r1.get("expandBtns"):
            await a.eval_json(r"""
            JSON.stringify((() => {
              const btns = Array.from(document.querySelectorAll('a,button,span,div'))
                .filter(e => e.offsetParent !== null)
                .filter(e => /展开|查看更多|查看全部/.test((e.textContent||'').trim()));
              btns.forEach(b => { try { b.click(); } catch(e){} });
              return btns.length;
            })())
            """)
            await a._tab.sleep(2)
            r2 = await a.eval_json(PROBE)
            print("\n--- 展开后 ---")
            print("secCount:", r2.get("secCount"), "secLens:", r2.get("secLens"))
            print("bodyLen:", r2.get("bodyLen"))
            with io.open("output/jd_expand_check.json", "w", encoding="utf-8") as f:
                json.dump({"before": r1, "after": r2}, f, ensure_ascii=False, indent=1)
        else:
            with io.open("output/jd_expand_check.json", "w", encoding="utf-8") as f:
                json.dump({"before": r1, "after": None}, f, ensure_ascii=False, indent=1)
        print("\nwritten output/jd_expand_check.json")
    finally:
        await a.close()

if __name__ == "__main__":
    asyncio.run(main())
