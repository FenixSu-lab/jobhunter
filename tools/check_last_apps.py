"""查看最近投递记录（用于投递后核对：平台/岗位/状态/校验信息/JD）。"""
import io
import sys

sys.path.insert(0, ".")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from jobhunter.core.db import get_conn

n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
platform = sys.argv[2] if len(sys.argv) > 2 else ""

with get_conn() as c, c.cursor() as cur:
    sql = """
        SELECT platform_cn, title, company, salary, status, detail,
               score, priority, applied_at, jd_full
        FROM v_applications
        {where}
        ORDER BY applied_at DESC
        LIMIT %s
    """.format(where="WHERE platform = %s" if platform else "")
    cur.execute(sql, (platform, n) if platform else (n,))
    rows = cur.fetchall()

for r in rows:
    print("-" * 70)
    print(f"{r['applied_at']} | {r['platform_cn']} | {r['status']} | {r['score']}分 {r['priority']}")
    print(f"{r['title']} | {r['company']} | {r['salary']}")
    print(f"校验: {r['detail']}")
    if r.get("jd_full"):
        head = str(r["jd_full"]).replace("\n", " ")[:120]
        print(f"JD: {head}")
