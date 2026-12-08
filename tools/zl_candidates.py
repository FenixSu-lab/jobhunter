import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.core.scoring import rank_jobs

with get_conn() as c, c.cursor() as cur:
    cur.execute("""
      SELECT platform, job_key, title, company, salary, city, experience, degree,
             url, jd_text, jd_analysis, raw_json
      FROM jh_jobs WHERE platform='zhilian'
    """)
    rows = cur.fetchall()

jobs = []
for r in rows:
    raw = {}
    try:
        raw = json.loads(r["raw_json"]) if r["raw_json"] else {}
    except Exception:
        raw = {}
    jobs.append(JobPosting(
        platform=r["platform"], job_id=r["job_key"], title=r["title"],
        company=r["company"] or "", salary=r["salary"] or "", city=r["city"] or "",
        experience=r["experience"] or "", degree=r["degree"] or "",
        jd_text=r["jd_text"] or "", url=r["url"] or "", raw=raw,
    ))

scored = rank_jobs(jobs)

out = []
for s in scored:
    if s.priority not in ("HIGH", "MEDIUM"):
        continue
    out.append({
        "priority": s.priority,
        "score": s.score,
        "title": s.job.title,
        "company": s.job.company,
        "salary": s.job.salary,
        "city": s.job.city,
        "jd_len": len(s.job.jd_text or ""),
        "jd_head": (s.job.jd_text or "")[:220].replace("\n", " "),
        "reasons": s.reasons[:2],
    })

io.open("output/zl_candidates.json", "w", encoding="utf-8").write(
    json.dumps(out, ensure_ascii=False, indent=1))
print("candidates:", len(out))
