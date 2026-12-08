import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn

titles = (
    "AI agent应用开发",
    "全栈开发工程师(J10293)",
    "AI应用开发工程师",
    "人工智能全栈工程师",
)

with get_conn() as c, c.cursor() as cur:
    cur.execute(
        "SELECT title, company, salary, LEFT(jd_text, 300) jd FROM jh_jobs "
        "WHERE platform='zhilian' AND title IN %s",
        (titles,),
    )
    rows = cur.fetchall()

for r in rows:
    print("=" * 60)
    print(r["title"], "|", r["company"], "|", r["salary"])
    print((r["jd"] or "").replace("\n", " ")[:260])
