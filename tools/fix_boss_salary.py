"""回填 BOSS 私有区数字：把历史记录的薪资乱码还原成正常数字。"""
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn


def fix(s: str) -> str:
    if not s:
        return s
    return re.sub(r"[\ue030-\ue039]", lambda m: str(ord(m.group(0)) - 0xE030), s)


with get_conn() as c, c.cursor() as cur:
    cur.execute("SELECT id, salary FROM jh_jobs WHERE platform='boss'")
    rows = cur.fetchall()
    n = 0
    for r in rows:
        fixed = fix(r["salary"])
        if fixed != r["salary"]:
            cur.execute("UPDATE jh_jobs SET salary=%s WHERE id=%s", (fixed, r["id"]))
            n += 1
    print(f"fixed {n} / {len(rows)} rows")

    cur.execute("SELECT title, company, salary FROM jh_jobs WHERE platform='boss' ORDER BY id DESC LIMIT 5")
    for r in cur.fetchall():
        print(f"  {r['title'][:32]:34s} | {r['company'][:16]:18s} | {r['salary']}")
