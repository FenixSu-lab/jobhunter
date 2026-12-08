import io
import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

lines = []
with get_conn() as c, c.cursor() as cur:
    cur.execute("""SELECT COUNT(*) total,
                          SUM(CASE WHEN jd_raw IS NOT NULL AND jd_raw<>'' THEN 1 ELSE 0 END) with_raw,
                          SUM(CASE WHEN jd_raw IS NULL OR jd_raw='' THEN 1 ELSE 0 END) no_raw,
                          SUM(CASE WHEN CHAR_LENGTH(jd_raw) < 100 AND jd_raw<>'' THEN 1 ELSE 0 END) too_short,
                          MIN(CHAR_LENGTH(jd_raw)) min_len,
                          MAX(CHAR_LENGTH(jd_raw)) max_len,
                          ROUND(AVG(CHAR_LENGTH(jd_raw)),0) avg_len
                   FROM jh_jobs""")
    s = cur.fetchone()
    lines.append("=== 全库 JD 抓取统计 ===")
    lines.append(f"总岗位      : {s['total']}")
    lines.append(f"已有原文    : {s['with_raw']}")
    lines.append(f"仍缺原文    : {s['no_raw']}")
    lines.append(f"原文<100字  : {s['too_short']}  ← 这类是抓取失败的")
    lines.append(f"长度 min/avg/max: {s['min_len']} / {s['avg_len']} / {s['max_len']}")
    lines.append("")

    lines.append("=== 仍缺原文的岗位（前 20）===")
    cur.execute("""SELECT id,title,company FROM jh_jobs
                   WHERE (jd_raw IS NULL OR jd_raw='') AND url<>'' ORDER BY id LIMIT 20""")
    for r in cur.fetchall():
        lines.append(f"  [{r['id']}] {r['title'][:30]} | {r['company'][:20]}")

    lines.append("")
    lines.append("=== 原文过短(<100字)的岗位（可能是失败）===")
    cur.execute("""SELECT id,title,company,CHAR_LENGTH(jd_raw) L,LEFT(jd_raw,60) h FROM jh_jobs
                   WHERE jd_raw<>'' AND CHAR_LENGTH(jd_raw)<100 ORDER BY L LIMIT 20""")
    for r in cur.fetchall():
        lines.append(f"  [{r['id']}] {r['L']}字 | {r['title'][:24]} | {r['company'][:14]} | {r['h']}")

with io.open("output/jd_stats.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print("written output/jd_stats.txt")
