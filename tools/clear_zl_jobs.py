import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("DELETE FROM jh_jobs WHERE platform=%s", ("zhilian",))
    print("cleared zhilian jobs:", cur.rowcount)
