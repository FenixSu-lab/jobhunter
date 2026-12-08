"""用库里真实 JD 重新分析并生成招呼语，验证加权维度 + 开场词质量"""
import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.base import JobPosting
from jobhunter.core.db import get_conn
from jobhunter.core.jd import analyze_jd, pick_opener_keyword
from jobhunter.core.greeting import generate_greeting

COMPANIES = ['%两氢一氧%', '%华艺进出口%', '%森策智果%', '%剧点%']

def main():
    out = []
    used = set()
    with get_conn() as c, c.cursor() as cur:
        for co in COMPANIES:
            cur.execute(
                "SELECT title,company,jd_text,url,score FROM jh_jobs "
                "WHERE company LIKE %s ORDER BY id DESC LIMIT 1", (co,))
            r = cur.fetchone()
            if not r or not r["jd_text"]:
                continue
            jd = r["jd_text"]
            a = analyze_jd(jd)
            job = JobPosting(
                platform="boss", job_id="x", title=r["title"], company=r["company"],
                jd_text=jd, url=r["url"] or "", raw={"jd_analysis": a},
            )
            g = generate_greeting(job, r["score"] or 80, used)
            out.append({
                "title": r["title"], "company": r["company"],
                "weighted_dims": [
                    {"dim": d["dim"], "hits": d["hits"],
                     "w": round(d["hits"] * {"现场交付":1.6,"需求与方案":1.5,"私有化部署":1.5,
                                             "RAG知识库":1.4,"Agent编排":1.4,"系统集成":1.25,
                                             "部署运维":1.15,"数据与SQL":1.1,"行业经验":1.2,
                                             "Python后端":1.0,"自动化":0.9,"团队与培训":0.55}.get(d["dim"],1.0),2)}
                    for d in a["dimensions"][:3]
                ],
                "opener_kw": pick_opener_keyword(a["dimensions"][0], jd) if a["dimensions"] else None,
                "greeting": g,
                "len": len(g),
            })
    with io.open("output/greet_v2.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("written")

if __name__ == "__main__":
    main()
