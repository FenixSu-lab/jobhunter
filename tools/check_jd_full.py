"""实测新 JD 提取：完整性 + 公司简介分离 + 分析覆盖度"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.platforms.boss import BossZhipinAdapter

# 挑几个 JD 较长的岗位实测
async def main():
    with get_conn() as c, c.cursor() as cur:
        cur.execute("""SELECT id,title,company,url FROM jh_jobs
                       WHERE url<>'' AND CHAR_LENGTH(jd_text)>600
                       ORDER BY CHAR_LENGTH(jd_text) DESC LIMIT 3""")
        rows = cur.fetchall()

    a = BossZhipinAdapter()
    await a.launch()
    out = []
    try:
        for r in rows:
            job = JobPosting(platform="boss", job_id=f"x{r['id']}", title=r["title"],
                             company=r["company"], url=r["url"], raw={})
            job = await a.get_job_detail(job)
            a_ = job.raw.get("jd_analysis") or {}
            jd = job.jd_text or ""
            out.append({
                "title": r["title"], "company": r["company"],
                "db_old_len": None,
                "new_jd_len": len(jd),
                "sec_titles": job.raw.get("jd_sec_titles"),
                "sec_count": job.raw.get("jd_sec_count"),
                "has_任职要求": "任职要求" in jd or "任职资格" in jd,
                "has_7": "7." in jd or "7、" in jd,
                "company_intro_separated": bool(job.raw.get("company_intro")),
                "company_intro_head": (job.raw.get("company_intro") or "")[:60],
                "req_count": len(a_.get("requirements") or []),
                "sent_count": a_.get("sent_count"),
                "must_have": (a_.get("must_have") or [])[:3],
                "tail": jd[-100:],
            })
            print(f"  done: {r['title']} jd_len={len(jd)}")
    finally:
        await a.close()

    with io.open("output/jd_full_check.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("written output/jd_full_check.json")

if __name__ == "__main__":
    asyncio.run(main())