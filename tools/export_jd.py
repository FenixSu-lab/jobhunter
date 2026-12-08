"""
导出所有 JD 到可读文件，方便人工校验抓取是否完整。

产物：
  output/jd_export.md   —— 每条岗位：元信息 + 原始JD + 清洗后JD + 分析结果
  output/jd_export.csv  —— 表格形式，便于 Excel 打开

用法：
  python -u tools/export_jd.py
  python -u tools/export_jd.py --applied   # 只导出已投递的
"""
import argparse
import csv
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.db import get_conn

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output")


def main(applied_only: bool):
    base = """SELECT j.id, j.title, j.company, j.salary, j.city, j.experience, j.degree,
                     j.url, j.jd_text, j.jd_raw, j.company_intro, j.jd_analysis,
                     j.score, j.priority,
                     (SELECT COUNT(*) FROM jh_applications a
                       WHERE a.platform=j.platform AND a.job_key=j.job_key) AS applied
              FROM jh_jobs j"""
    if applied_only:
        base += " WHERE EXISTS (SELECT 1 FROM jh_applications a WHERE a.platform=j.platform AND a.job_key=j.job_key)"
    base += " ORDER BY j.id DESC"

    with get_conn() as c, c.cursor() as cur:
        cur.execute(base)
        rows = cur.fetchall()

    md = io.StringIO()
    md.write("# JD 抓取校验导出\n\n")
    md.write(f"共 {len(rows)} 条\n\n")

    csv_path = os.path.join(OUT_DIR, "jd_export.csv")
    with io.open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "职位", "公司", "薪资", "城市", "经验", "学历",
                    "是否已投", "jd_raw长度", "jd_text长度", "公司简介长度", "URL"])
        for r in rows:
            w.writerow([
                r["id"], r["title"], r["company"], r["salary"], r["city"],
                r["experience"], r["degree"], r["applied"],
                len(r["jd_raw"] or ""), len(r["jd_text"] or ""),
                len(r["company_intro"] or ""), r["url"],
            ])

    for r in rows:
        md.write(f"## [{r['id']}] {r['title']} — {r['company']}\n\n")
        md.write(f"- 薪资：{r['salary'] or '-'} | 城市：{r['city'] or '-'} | "
                 f"经验：{r['experience'] or '-'} | 学历：{r['degree'] or '-'}\n")
        md.write(f"- 评分：{r['score']} / {r['priority']} | 已投递：{'是' if r['applied'] else '否'}\n")
        md.write(f"- URL：{r['url']}\n")
        md.write(f"- 长度：原文 {len(r['jd_raw'] or '')} 字 / 清洗后 {len(r['jd_text'] or '')} 字 "
                 f"/ 公司简介 {len(r['company_intro'] or '')} 字\n\n")

        a = None
        if r["jd_analysis"]:
            try:
                a = json.loads(r["jd_analysis"])
            except Exception:
                a = None
        if a:
            dims = "、".join(f"{d['dim']}({d['hits']})" for d in a.get("dimensions", [])[:5])
            md.write(f"**能力维度**：{dims}\n\n")
            if a.get("must_have"):
                md.write("**硬性条件**：\n")
                for m in a["must_have"]:
                    md.write(f"- {m}\n")
                md.write("\n")
            if a.get("requirements"):
                md.write("**需求句**：\n")
                for i, q in enumerate(a["requirements"], 1):
                    md.write(f"{i}. {q}\n")
                md.write("\n")

        md.write("**JD 原文（未清洗）**：\n\n```\n")
        md.write((r["jd_raw"] or "（未抓取）"))
        md.write("\n```\n\n")

        if r["company_intro"]:
            md.write("**公司简介（已分离）**：\n\n```\n")
            md.write(r["company_intro"])
            md.write("\n```\n\n")

        md.write("---\n\n")

    md_path = os.path.join(OUT_DIR, "jd_export.md")
    with io.open(md_path, "w", encoding="utf-8") as f:
        f.write(md.getvalue())

    print(f"已导出\n  {md_path}\n  {csv_path}")
    filled = sum(1 for r in rows if r["jd_raw"])
    print(f"共 {len(rows)} 条，其中已抓到 JD 原文 {filled} 条，"
          f"缺失 {len(rows) - filled} 条")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("--applied", action="store_true", help="只导出已投递岗位")
    args = p.parse_args()
    main(args.applied)