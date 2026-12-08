import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn

like = ["%智能体开发%", "%AI agent%", "%RD19%", "%陈华钧%", "%机器学习%", "%AI全栈%", "%AI云平台%", "%流程自动化架构师%"]

with get_conn() as c, c.cursor() as cur:
    for pat in like:
        cur.execute(
            "SELECT title, company, salary, jd_text, LENGTH(jd_text) n FROM jh_jobs "
            "WHERE platform='zhilian' AND title LIKE %s LIMIT 3",
            (pat,),
        )
        for r in cur.fetchall():
            print("=" * 70)
            print(f"{r['title']} | {r['company']} | {r['salary']} | JD {r['n']}字")
            print((r["jd_text"] or "").replace("\n", " ")[:420])
