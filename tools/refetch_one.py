"""单独回填指定 job_key 的 JD，并打印视图里的结果"""
import asyncio
import io
import sys

sys.path.insert(0, '.')
from jobhunter.core.base import JobPosting
from jobhunter.core.db import ensure_schema, get_conn, save_jobs
from jobhunter.platforms.boss import BossZhipinAdapter

JOB_KEY = "boss_87828c41306fdee40nx43Nu8EFRQ"  # 剧点 FDE交付架构师


async def main():
    ensure_schema()
    with get_conn() as c, c.cursor() as cur:
        cur.execute("SELECT * FROM jh_jobs WHERE job_key=%s", (JOB_KEY,))
        r = cur.fetchone()
    if not r:
        print("not found"); return

    a = BossZhipinAdapter()
    await a.launch()
    try:
        job = JobPosting(
            platform=r["platform"], job_id=r["job_key"], title=r["title"],
            company=r["company"] or "", salary=r["salary"] or "", city=r["city"] or "",
            experience=r["experience"] or "", degree=r["degree"] or "",
            url=r["url"], raw={},
        )
        job = await a.get_job_detail(job)
        save_jobs([job])
    finally:
        await a.close()

    with get_conn() as c, c.cursor() as cur:
        cur.execute("""SELECT title, company, jd_len, has_jd_raw, top_dim,
                              CHAR_LENGTH(jd_raw) raw_len,
                              CHAR_LENGTH(jd_text) clean_len,
                              CHAR_LENGTH(company_intro) intro_len,
                              jd_full
                       FROM v_applications WHERE job_key=%s""", (JOB_KEY,))
        v = cur.fetchone()

    out = []
    out.append(f"职位: {v['title']} | {v['company']}")
    out.append(f"原文长度: {v['raw_len']} | 清洗后长度: {v['clean_len']} | 公司简介长度: {v['intro_len']}")
    out.append(f"首维度: {v['top_dim']}")
    out.append("=" * 70)
    out.append("JD 原文（jd_full）:")
    out.append("=" * 70)
    out.append(v["jd_full"] or "")
    with io.open("output/jv_verify.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print("written output/jv_verify.txt")


if __name__ == "__main__":
    asyncio.run(main())