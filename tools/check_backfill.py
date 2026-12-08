import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("""SELECT COUNT(*) total,
                          SUM(CASE WHEN jd_raw IS NOT NULL AND jd_raw<>'' THEN 1 ELSE 0 END) with_raw,
                          SUM(CASE WHEN jd_analysis IS NOT NULL AND jd_analysis<>'' THEN 1 ELSE 0 END) with_analysis
                   FROM jh_jobs""")
    print("jh_jobs:", cur.fetchone())
    cur.execute("""SELECT COUNT(*) total,
                          SUM(CASE WHEN j.jd_raw IS NOT NULL AND j.jd_raw<>'' THEN 1 ELSE 0 END) applied_with_raw
                   FROM jh_applications a
                   LEFT JOIN jh_jobs j ON j.platform=a.platform AND j.job_key=a.job_key""")
    print("applications joined:", cur.fetchone())
