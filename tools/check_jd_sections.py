"""探明 .job-sec-text 的归属：哪个是职位描述，哪个是公司介绍（用父级 class 判定）"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nodriver
from jobhunter.core.db import get_conn
from jobhunter.platforms.boss import BossZhipinAdapter

PROBE = r"""
JSON.stringify((() => {
  const secs = Array.from(document.querySelectorAll('.job-sec-text'));
  return secs.map((s, i) => {
    // 向上找 3 层里带 company / job-detail-section 的祖先
    let anc = [];
    let p = s;
    for (let k = 0; k < 5 && p; k++) {
      p = p.parentElement;
      if (!p) break;
      const cls = (p.className || '').toString();
      if (cls) anc.push(cls.slice(0, 70));
    }
    return {
      i,
      len: (s.textContent || '').trim().length,
      head: (s.textContent || '').trim().slice(0, 100),
      ancestors: anc,
      inCompany: anc.some(c => /company/i.test(c)),
      sectionTitle: (() => {
        const sec = s.closest('.job-detail-section');
        if (!sec) return '';
        const h = sec.querySelector('h3, .section-title, [class*="title"]');
        return h ? (h.textContent||'').trim().slice(0, 20) : '';
      })(),
    };
  });
})())
"""

async def main():
    with get_conn() as c, c.cursor() as cur:
        cur.execute("SELECT id,title,url FROM jh_jobs WHERE company LIKE %s AND url<>'' ORDER BY id LIMIT 1",
                    ('%剧点%',))
        row = cur.fetchone()
    print("target:", row["id"], row["title"])
    a = BossZhipinAdapter()
    await a.launch()
    try:
        await a._tab.get(row["url"])
        await a._tab.sleep(6)
        info = await a.eval_json(PROBE)
        for x in info or []:
            print(f"\n[i={x['i']}] len={x['len']} inCompany={x['inCompany']} section={x['sectionTitle']!r}")
            print("  head:", x["head"][:90])
            print("  ancestors:", x["ancestors"][:3])
        with io.open("output/jd_sec_struct.json", "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
    finally:
        await a.close()

if __name__ == "__main__":
    asyncio.run(main())
