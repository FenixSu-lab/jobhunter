import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("SHOW COLUMNS FROM jh_jobs LIKE 'jd_analysis'")
    print("jd_analysis column:", cur.fetchall())
    cur.execute("SELECT COUNT(*) c FROM v_applications")
    print("view rows:", cur.fetchone())
    cur.execute("""SELECT id, applied_at, title, company, status, CHAR_LENGTH(jd_text) jd_len
                   FROM v_applications ORDER BY id DESC LIMIT 5""")
    for r in cur.fetchall():
        print(r)
