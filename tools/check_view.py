import io
import sys
sys.path.insert(0, '.')
from jobhunter.core.db import ensure_schema, get_conn

ensure_schema()
with get_conn() as c, c.cursor() as cur:
    cur.execute("""
      SELECT id, title, company, score, status, has_jd_raw, jd_len, top_dim,
             LEFT(jd_full, 300) jd_head
      FROM v_applications ORDER BY applied_at DESC LIMIT 12
    """)
    rows = cur.fetchall()

lines = []
for r in rows:
    lines.append(f"[{r['id']}] raw={r['has_jd_raw']} len={r['jd_len']} dim={r['top_dim']} "
                 f"| {r['title']} | {r['company']}")
    lines.append(f"     {r['jd_head']}")
    lines.append("")

with io.open("output/view_check.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("written output/view_check.txt")
