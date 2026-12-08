"""单独验证剧点岗位：新提取逻辑下 JD 是否完整（7条职责+任职要求）"""
import asyncio
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.platforms.boss import BossZhipinAdapter


async def main():
    with get_conn() as c, c.cursor() as cur:
        cur.execute("SELECT id,title,company,url,jd_text FROM jh_jobs WHERE company LIKE %s AND url<>'' ORDER BY id LIMIT 1",
                    ('%剧点%',))
        r = cur.fetchone()
    print("target:", r["id"], r["title"], "old_len=", len(r["jd_text"] or ""))

    a = BossZhipinAdapter()
    await a.launch()
    try:
        job = JobPosting(platform="boss", job_id="t", title=r["title"],
                         company=r["company"], url=r["url"], raw={})
        job = await a.get_job_detail(job)
        jd = job.jd_text or ""
        an = job.raw.get("jd_analysis") or {}

        report = {
            "title": r["title"], "company": r["company"],
            "old_len": len(r["jd_text"] or ""),
            "new_len": len(jd),
            "sec_titles": job.raw.get("jd_sec_titles"),
            "company_intro_sep": bool(job.raw.get("company_intro")),
            "company_intro_head": (job.raw.get("company_intro") or "")[:50],
            "has_任职要求": ("任职要求" in jd) or ("任职资格" in jd),
            "has_职责7": ("7." in jd) or ("7、" in jd),
            "req_count": len(an.get("requirements") or []),
            "sent_count": an.get("sent_count"),
            "dims": [d["dim"] for d in (an.get("dimensions") or [])[:4]],
        }
        with io.open("output/jv_new.txt", "w", encoding="utf-8") as f:
            f.write(json.dumps(report, ensure_ascii=False, indent=1))
            f.write("\n\n=== 完整 JD ===\n")
            f.write(jd)
            f.write("\n\n=== 需求句 ===\n")
            for i, x in enumerate(an.get("requirements") or [], 1):
                f.write(f"{i}. {x}\n")
        print("written output/jv_new.txt")
    finally:
        await a.close()

if __name__ == "__main__":
    asyncio.run(main())