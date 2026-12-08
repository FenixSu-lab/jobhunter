import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn

pats = ["%AI agent%", "%知识库研发%", "%数字转型%", "%Agent开发%", "%大模型专家%"]

with get_conn() as c, c.cursor() as cur:
    for pat in pats:
        cur.execute(
            "SELECT title, company, salary, LENGTH(jd_text) n, LEFT(jd_text, 260) jd "
            "FROM jh_jobs WHERE platform='zhilian' AND title LIKE %s LIMIT 3",
            (pat,),
        )
        for r in cur.fetchall():
            print("=" * 70)
            print(f"{r['title']} | {r['company']} | {r['salary']} | JD {r['n']}字")
            print((r["jd"] or "").replace("\n", " ")[:240])
