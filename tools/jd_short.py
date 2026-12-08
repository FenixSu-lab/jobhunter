import io
import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

lines = []
with get_conn() as c, c.cursor() as cur:
    cur.execute("""SELECT id,title,company,url,CHAR_LENGTH(jd_raw) L,jd_raw
                   FROM jh_jobs WHERE jd_raw<>'' AND CHAR_LENGTH(jd_raw)<100 ORDER BY L""")
    rows = cur.fetchall()

for r in rows:
    lines.append(f"[{r['id']}] {r['L']}字 | {r['title']} | {r['company']}")
    lines.append(f"     url: {r['url']}")
    lines.append(f"     全文: {r['jd_raw']}")
    lines.append("")

with io.open("output/jd_short.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(f"{len(rows)} rows -> output/jd_short.txt")
