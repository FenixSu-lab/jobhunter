import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("""SELECT id,title,company,CHAR_LENGTH(jd_text) L,RIGHT(jd_text,120) tail
                   FROM jh_jobs WHERE jd_text IS NOT NULL AND CHAR_LENGTH(jd_text)>100
                   ORDER BY id DESC LIMIT 12""")
    rows = []
    for r in cur.fetchall():
        rows.append({
            "id": r["id"], "title": r["title"], "company": r["company"],
            "len": r["L"],
            "tail": (r["tail"] or "").replace("\n", " "),
            "ends_ok": (r["tail"] or "").strip()[-1:] in "。；;)）.!！",
        })

with io.open("output/jd_tails.json", "w", encoding="utf-8") as f:
    json.dump(rows, f, ensure_ascii=False, indent=1)
print("written")
