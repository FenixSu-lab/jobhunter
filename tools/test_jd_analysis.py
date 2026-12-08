"""验证 JD 清洗与分析在真实数据上的效果（用库里已存的剧点 JD）"""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.db import get_conn
from jobhunter.core.jd import analyze_jd, clean_jd

IDS = [82, 76, 79]  # 剧点 / 某大型互联网 / 贝思母婴

def main():
    out = []
    with get_conn() as c, c.cursor() as cur:
        for jid in IDS:
            cur.execute("SELECT id,title,company,jd_text FROM jh_jobs WHERE id=%s", (jid,))
            r = cur.fetchone()
            if not r:
                continue
            raw = r["jd_text"] or ""
            a = analyze_jd(raw)
            out.append({
                "id": r["id"],
                "title": r["title"],
                "company": r["company"],
                "raw_len": len(raw),
                "clean_len": len(a["clean_text"]),
                "noise_removed": "kanzhun" not in a["clean_text"] and "BOSS直聘" not in a["clean_text"],
                "dimensions": [{"dim": d["dim"], "hits": d["hits"], "kw": d["keywords"][:4]}
                               for d in a["dimensions"][:5]],
                "requirements": a["requirements"][:3],
                "must_have": a["must_have"],
            })
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "output", "jd_analysis_check.json")
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("written", path)

if __name__ == "__main__":
    main()