import sys, json, io
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute("SELECT id,title,company,jd_text FROM jh_jobs WHERE id=82")
    r = cur.fetchone()

jd = r['jd_text'] or ''
out = []
out.append(f"id={r['id']} title={r['title']} company={r['company']} len={len(jd)}")
out.append("=" * 60)
out.append(jd)
out.append("=" * 60)
for kw in ["私有化", "方案设计"]:
    idx = 0
    while True:
        idx = jd.find(kw, idx)
        if idx < 0:
            break
        out.append(f"\n>>> 「{kw}」上下文: ...{jd[max(0,idx-70):idx+70]}...")
        idx += 1

with io.open("output/jv82.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("written output/jv82.txt")
