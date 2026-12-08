import json
import sys
from collections import Counter, defaultdict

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

per_kw = defaultdict(lambda: Counter())
best = defaultdict(list)
for r in rows:
    raw = json.loads(r["raw_json"]) if r["raw_json"] else {}
    kw = raw.get("keyword", "?")
    job = JobPosting(
        platform="zhilian", job_id=r["job_key"], title=r["title"], company=r["company"] or "",
        salary=r["salary"] or "", city=r["city"] or "", experience=r["experience"] or "",
        degree=r["degree"] or "", jd_text=r["jd_text"] or "", url=r["url"] or "", raw=raw,
    )
    s = score_job(job)
    per_kw[kw]["total"] += 1
    per_kw[kw][s.priority] += 1
    if s.priority in ("HIGH", "MEDIUM"):
        best[kw].append((s.score, job.title, job.company))

print("按搜索词统计（去重后的卡片池）：")
for kw, c in per_kw.items():
    print(f"  {kw:12s} 总{c['total']:3d} | HIGH {c['HIGH']:2d} | MEDIUM {c['MEDIUM']:2d} | SKIP {c['SKIP']:3d}")

print("\n各搜索词的合格岗位：")
for kw, items in best.items():
    print(f"[{kw}]")
    for sc, t, co in sorted(items, reverse=True):
        print(f"   {sc:3d} {t} | {co}")
