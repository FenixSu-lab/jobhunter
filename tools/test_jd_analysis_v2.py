"""离线验证 JD 分析：中文（剧点）+ 英文（美国道富）"""
import io
import json
import sys

sys.path.insert(0, '.')
from jobhunter.core.db import get_conn
from jobhunter.core.jd import analyze_jd

TARGETS = [('%剧点%', 'FDE交付架构师'), ('%美国道富%', 'AI 应用开发')]

def main():
    out = []
    with get_conn() as c, c.cursor() as cur:
        for pat, label in TARGETS:
            cur.execute("SELECT title,company,jd_text FROM jh_jobs "
                        "WHERE company LIKE %s AND jd_text IS NOT NULL ORDER BY CHAR_LENGTH(jd_text) DESC LIMIT 1",
                        (pat,))
            r = cur.fetchone()
            if not r:
                continue
            a = analyze_jd(r["jd_text"])
            out.append({
                "label": label,
                "jd_len": len(r["jd_text"]),
                "clean_len": len(a["clean_text"]),
                "sent_count": a["sent_count"],
                "req_count": len(a["requirements"]),
                "dims": [{"d": d["dim"], "hits": d["hits"]} for d in a["dimensions"][:5]],
                "requirements": a["requirements"][:10],
                "must_have": a["must_have"][:4],
            })
    with io.open("output/jd_analysis_v2.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("written")

if __name__ == "__main__":
    main()
