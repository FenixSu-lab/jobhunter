"""清理智联被污染的 JD 数据，并把已误投的记录标记出来"""
import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.db import get_conn

with get_conn() as c, c.cursor() as cur:
    # 1) 已投递记录标记为 JD 错位（保留审计，不算有效投递）
    cur.execute("""
        UPDATE jh_applications
        SET status='wrong_jd',
            detail='JD抓取错位导致误投（已修复：改为按标题定位+面板标题校验）'
        WHERE platform='zhilian' AND status IN ('sent','failed')
    """)
    marked = cur.rowcount

    # 2) 删除智联的职位数据（JD 全是错的，重新抓）
    cur.execute("DELETE FROM jh_jobs WHERE platform='zhilian'")
    deleted = cur.rowcount

    cur.execute("SELECT COUNT(*) c FROM jh_jobs WHERE platform='zhilian'")
    left = cur.fetchone()["c"]

    cur.execute("""SELECT status, COUNT(*) c FROM jh_applications
                   WHERE platform='zhilian' GROUP BY status""")
    agg = [{k: str(v) for k, v in r.items()} for r in cur.fetchall()]

print(f"标记误投记录: {marked}")
print(f"删除智联职位: {deleted}，剩余: {left}")
print("智联投递状态汇总:", json.dumps(agg, ensure_ascii=False))
