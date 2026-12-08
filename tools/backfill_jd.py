"""
回填：用新的抓取+清洗+分析逻辑，重新抓取库里所有岗位的 JD 并写回数据库。

用途：
  1. 修正历史脏数据（旧流程把公司介绍混进 JD、未清洗噪声）
  2. 让 jd_raw（原文）落库，便于人工校验

用法：
  python -u tools/backfill_jd.py            # 只补 jd_raw 为空的
  python -u tools/backfill_jd.py --all      # 全部重抓
  python -u tools/backfill_jd.py --limit 20 # 限制条数
"""
import argparse
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.base import JobPosting
from jobhunter.core.db import ensure_schema, get_conn, save_jobs
from jobhunter.platforms.boss import BossZhipinAdapter


async def main(only_missing: bool, limit: int | None, delay: float, applied_only: bool):
    ensure_schema()
    sql = ("SELECT j.id, j.platform, j.job_key, j.title, j.company, j.salary, j.city, "
           "j.experience, j.degree, j.url FROM jh_jobs j WHERE j.url IS NOT NULL AND j.url <> ''")
    if applied_only:
        sql += (" AND EXISTS (SELECT 1 FROM jh_applications a "
                "WHERE a.platform=j.platform AND a.job_key=j.job_key)")
    if only_missing:
        sql += " AND (j.jd_raw IS NULL OR j.jd_raw = '')"
    sql += " ORDER BY j.id"
    if limit:
        sql += f" LIMIT {int(limit)}"

    with get_conn() as c, c.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()

    total = len(rows)
    print(f"待回填 {total} 条")

    a = BossZhipinAdapter()
    await a.launch()
    ok = fail = 0
    try:
        for i, r in enumerate(rows, 1):
            job = JobPosting(
                platform=r["platform"], job_id=r["job_key"], title=r["title"],
                company=r["company"] or "", salary=r["salary"] or "", city=r["city"] or "",
                experience=r["experience"] or "", degree=r["degree"] or "",
                url=r["url"], raw={},
            )
            try:
                job = await a.get_job_detail(job)
                if job.raw.get("jd_raw"):
                    save_jobs([job])
                    ok += 1
                    flag = "OK "
                else:
                    fail += 1
                    flag = "MISS"
            except Exception as exc:
                fail += 1
                flag = f"ERR({str(exc)[:30]})"
            print(f"[{i}/{total}] {flag} {r['title'][:26]} | {r['company'][:14]}")
            await a._tab.sleep(delay)
    finally:
        await a.close()
    print(f"\n完成：成功 {ok}，失败 {fail}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("--all", action="store_true", help="全部重抓（默认只补缺失）")
    p.add_argument("--applied", action="store_true", help="只补【已投递】的岗位（优先）")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--delay", type=float, default=3.0)
    args = p.parse_args()
    asyncio.run(main(only_missing=not args.all, limit=args.limit,
                     delay=args.delay, applied_only=args.applied))