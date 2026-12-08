import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("""
      SELECT a.id, a.title, a.company, a.score, a.status,
             CHAR_LENGTH(j.jd_text) jd_len, LEFT(j.jd_text, 80) jd_head
      FROM jh_applications a
      LEFT JOIN jh_jobs j ON j.platform=a.platform AND j.job_key=a.job_key
      WHERE a.platform='zhilian' AND a.applied_at >= NOW() - INTERVAL 90 MINUTE
      ORDER BY a.id DESC
    """)
    rows = [{k: str(v) for k, v in r.items()} for r in cur.fetchall()]

io.open("output/zl_wrong.txt", "w", encoding="utf-8").write(
    json.dumps(rows, ensure_ascii=False, indent=1))
print("rows:", len(rows))
