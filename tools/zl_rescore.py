"""用库里已抓好的智联 JD 重新打分，输出筛选清单（不爬取、不投递）"""
import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.core.scoring import rank_jobs, summarize

with get_conn() as c, c.cursor() as cur:
    cur.execute("""
      SELECT platform, job_key, title, company, salary, city, experience, degree,
             url, jd_text, jd_raw, jd_analysis, raw_json
      FROM jh_jobs WHERE platform='zhilian' ORDER BY id
    """)
    rows = cur.fetchall()

jobs = []
for r in rows:
    raw = {}
    try:
        raw = json.loads(r["raw_json"]) if r["raw_json"] else {}
    except Exception:
        raw = {}
    if r["jd_analysis"]:
        try:
            raw["jd_analysis"] = json.loads(r["jd_analysis"])
        except Exception:
            pass
    jobs.append(JobPosting(
        platform=r["platform"], job_id=r["job_key"], title=r["title"],
        company=r["company"] or "", salary=r["salary"] or "", city=r["city"] or "",
        experience=r["experience"] or "", degree=r["degree"] or "",
        jd_text=r["jd_text"] or "", url=r["url"] or "", raw=raw,
    ))

scored = rank_jobs(jobs)

io.open("output/zl_rescore.json", "w", encoding="utf-8").write(json.dumps(
    [{"title": s.job.title, "company": s.job.company, "score": s.score,
      "priority": s.priority, "reasons": s.reasons,
      "jd_len": len(s.job.jd_text or "")} for s in scored],
    ensure_ascii=False, indent=1))
print("scored:", len(scored), "-> output/zl_rescore.json")
