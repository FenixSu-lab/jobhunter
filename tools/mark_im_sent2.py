import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, ".")

from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    for pat in ("%安硕%", "%昇灵%"):
        cur.execute(
            "SELECT id, title, company, detail FROM jh_applications "
            "WHERE platform='zhilian' AND company LIKE %s ORDER BY applied_at DESC LIMIT 1",
            (pat,),
        )
        r = cur.fetchone()
        if not r:
            print("未找到:", pat)
            continue
        detail = r["detail"] or ""
        if "已补发定制招呼语" not in detail:
            detail += "；已补发定制招呼语（IM）"
            cur.execute("UPDATE jh_applications SET detail=%s WHERE id=%s", (detail, r["id"]))
        print("updated:", r["id"], "|", r["title"], "|", detail)
