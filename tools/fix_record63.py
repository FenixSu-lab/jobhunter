import sys
sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    cur.execute(
        "UPDATE jh_applications SET status=%s, detail=%s "
        "WHERE id=%s AND status=%s",
        ("sent", "对话已开启（按钮显示继续沟通），旧逻辑误判", 63, "failed"),
    )
    print("updated rows:", cur.rowcount)
    cur.execute("SELECT id, status, detail FROM jh_applications WHERE id=63")
    print(cur.fetchone())
