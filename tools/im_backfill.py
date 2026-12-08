"""给已投递但只收到平台模板的岗位，补发定制招呼语（智联 IM）。"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.core.greeting import generate_greeting
from jobhunter.platforms.zhilian import ZhilianAdapter

TARGETS = [("%安硕%", "苏州安硕数科"), ("%昇灵%", "昆明昇灵")]

jobs = []
with get_conn() as c, c.cursor() as cur:
    for pat, label in TARGETS:
        cur.execute(
            "SELECT job_key, title, company, salary, city, experience, degree, url, jd_text, raw_json "
            "FROM jh_jobs WHERE platform='zhilian' AND company LIKE %s "
            "ORDER BY LENGTH(jd_text) DESC LIMIT 1",
            (pat,),
        )
        r = cur.fetchone()
        if not r:
            print(f"[skip] 库里没有 {label}")
            continue
        jobs.append(JobPosting(
            platform="zhilian", job_id=r["job_key"], title=r["title"], company=r["company"],
            salary=r["salary"] or "", city=r["city"] or "", experience=r["experience"] or "",
            degree=r["degree"] or "", jd_text=r["jd_text"] or "", url=r["url"] or "",
            raw=json.loads(r["raw_json"]) if r["raw_json"] else {},
        ))


async def main() -> None:
    if not jobs:
        return
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()
        used: set[str] = set()
        for job in jobs:
            msg = generate_greeting(job, 80, used)
            print(f"\n[{job.company}] {job.title}\n  {msg}")
            ok = await a.send_im_message(job.company, msg, job.title)
            print("  ->", "OK" if ok else "FAIL")
            await a._tab.sleep(15)
    finally:
        await a.close()


asyncio.run(main())
