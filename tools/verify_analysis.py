import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

COMPANIES = ['%两氢一氧%', '%华艺进出口%', '%森策智果%']

out = []
with get_conn() as c, c.cursor() as cur:
    for co in COMPANIES:
        cur.execute(
            "SELECT id,title,company,jd_text,jd_analysis FROM jh_jobs "
            "WHERE company LIKE %s ORDER BY id DESC LIMIT 1", (co,))
        r = cur.fetchone()
        if not r:
            out.append({"company": co, "error": "not found"})
            continue
        a = json.loads(r["jd_analysis"]) if r["jd_analysis"] else None
        jd = r["jd_text"] or ""
        out.append({
            "title": r["title"],
            "company": r["company"],
            "jd_len": len(jd),
            "有分析": bool(a),
            "top_dimensions": [
                {"dim": d["dim"], "hits": d["hits"],
                 "kw": d["keywords"][:5],
                 "kw_in_jd": [k for k in d["keywords"] if k in jd][:5]}
                for d in (a["dimensions"][:3] if a else [])
            ],
            "requirements": (a["requirements"][:2] if a else []),
            "jd_head": jd[:150],
        })

with io.open("output/verify_analysis.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print("written")
