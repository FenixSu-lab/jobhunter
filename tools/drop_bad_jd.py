"""删除智联中 JD 错位的历史记录（宇视 RD19：存的是 Python JD，真实岗位是 Java）。"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute(
        "SELECT job_key, title, company, LEFT(jd_text, 40) jd FROM jh_jobs "
        "WHERE platform='zhilian' AND (title LIKE %s OR title LIKE %s)",
        ("%RD19%", "%软件开发工程师%"),
    )
    rows = cur.fetchall()
    for r in rows:
        print("candidate:", r["job_key"], "|", r["title"], "|", r["company"], "|", r["jd"])

    cur.execute(
        "DELETE FROM jh_jobs WHERE platform='zhilian' AND title LIKE %s AND company LIKE %s",
        ("%RD19%", "%宇视%"),
    )
    print("deleted:", cur.rowcount)
