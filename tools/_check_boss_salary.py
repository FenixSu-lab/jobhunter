import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute(
        "SELECT title, company, salary, city FROM jh_jobs "
        "WHERE platform='boss' ORDER BY id DESC LIMIT 8"
    )
    for r in cur.fetchall():
        print(f"{r['title'][:34]:36s} | {r['company'][:18]:20s} | {r['salary']!r:12s} | {r['city']}")
