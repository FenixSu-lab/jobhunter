import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("""
      SELECT a.id, a.title, a.company, a.job_key,
             (SELECT COUNT(*) FROM jh_jobs j WHERE j.platform=a.platform AND j.job_key=a.job_key) hit_key,
             (SELECT COUNT(*) FROM jh_jobs j WHERE j.platform=a.platform
                AND j.title=a.title AND j.company=a.company) hit_title_company
      FROM jh_applications a ORDER BY a.id
    """)
    rows = cur.fetchall()
    print(f"{'id':>3} | {'job_key命中':^10} | {'标题+公司命中':^12} | title")
    for r in rows:
        print(f"{r['id']:>3} | {r['hit_key']:^10} | {r['hit_title_company']:^12} | {r['title'][:22]} | {r['job_key']}")
