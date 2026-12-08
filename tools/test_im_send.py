"""实测：向已投递的博煜会话补发定制招呼语（真实发送，仅一条）。"""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.core.greeting import generate_greeting
from jobhunter.platforms.zhilian import ZhilianAdapter

with get_conn() as c, c.cursor() as cur:
    cur.execute(
        "SELECT job_key, title, company, salary, city, experience, degree, url, jd_text, raw_json "
        "FROM jh_jobs WHERE platform='zhilian' AND company LIKE %s LIMIT 1",
        ("%博煜%",),
    )
    r = cur.fetchone()

if not r:
    raise SystemExit("博煜的岗位记录不在库里")

job = JobPosting(
    platform="zhilian", job_id=r["job_key"], title=r["title"], company=r["company"],
    salary=r["salary"] or "", city=r["city"] or "", experience=r["experience"] or "",
    degree=r["degree"] or "", jd_text=r["jd_text"] or "", url=r["url"] or "",
    raw=json.loads(r["raw_json"]) if r["raw_json"] else {},
)

msg = generate_greeting(job, 90, set())
print("岗位:", job.title, "|", job.company)
print("招呼语:", msg)


async def main() -> None:
    a = ZhilianAdapter()
    await a.launch()
    try:
        await a.ensure_login()
        ok = await a.send_im_message(job.company, msg, job.title)
        print("发送结果:", ok)
    finally:
        await a.close()


asyncio.run(main())
