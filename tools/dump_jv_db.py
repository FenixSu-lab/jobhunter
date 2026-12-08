import io
import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("""SELECT id, title, company, url,
                          CHAR_LENGTH(jd_raw) raw_len,
                          CHAR_LENGTH(jd_text) clean_len,
                          CHAR_LENGTH(company_intro) intro_len,
                          OCTET_LENGTH(jd_raw) raw_bytes,
                          jd_raw, jd_text
                   FROM jh_jobs
                   WHERE company LIKE %s
                   ORDER BY id LIMIT 1""", ('%剧点%',))
    r = cur.fetchone()

if not r:
    print("not found")
    sys.exit()

lines = []
lines.append(f"id={r['id']} {r['title']} | {r['company']}")
lines.append(f"url={r['url']}")
lines.append(f"jd_raw   : {r['raw_len']} 字符 / {r['raw_bytes']} 字节")
lines.append(f"jd_text  : {r['clean_len']} 字符")
lines.append(f"company  : {r['intro_len']} 字符")
lines.append("")
lines.append("=" * 70)
lines.append("jd_raw 原文（完整）")
lines.append("=" * 70)
lines.append(r["jd_raw"] or "（空）")
lines.append("")
lines.append("=" * 70)
lines.append("jd_raw 最后 200 字符")
lines.append("=" * 70)
lines.append((r["jd_raw"] or "")[-200:])
lines.append("")
lines.append("=" * 70)
lines.append("jd_text 清洗后（完整）")
lines.append("=" * 70)
lines.append(r["jd_text"] or "（空）")

with io.open("output/jv_db_dump.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("written output/jv_db_dump.txt")
