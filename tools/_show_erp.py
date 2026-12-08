import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute(
        "SELECT title, company, salary, jd_text FROM jh_jobs "
        "WHERE platform='zhilian' AND title LIKE %s",
        ("%erp%",),
    )
    for r in cur.fetchall():
        print("=" * 60)
        print(r["title"], "|", r["company"], "|", r["salary"])
        print((r["jd_text"] or "").replace("\n", " ")[:500])
