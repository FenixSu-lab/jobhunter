import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.core.scoring import score_job

with get_conn() as c, c.cursor() as cur:
    cur.execute(
        "SELECT job_key, title, company, salary, city, experience, degree, url, jd_text, raw_json "
        "FROM jh_jobs WHERE platform='zhilian'"
    )
    rows = cur.fetchall()

for r in rows:
    job = JobPosting(
        platform="zhilian", job_id=r["job_key"], title=r["title"], company=r["company"] or "",
        salary=r["salary"] or "", city=r["city"] or "", experience=r["experience"] or "",
        degree=r["degree"] or "", jd_text=r["jd_text"] or "", url=r["url"] or "",
        raw=json.loads(r["raw_json"]) if r["raw_json"] else {},
    )
    s = score_job(job)
    if s.priority in ("HIGH", "MEDIUM"):
        print(f"[{s.priority} {s.score}] {job.title} | {job.company} | {job.salary}")
        print(f"    {s.reasons[0]}")
