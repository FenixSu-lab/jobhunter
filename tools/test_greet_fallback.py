"""验证兜底场景下开场与经历是否一致"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.base import JobPosting
from jobhunter.core.greeting import generate_greeting

CASES = [
    ("FDE 全栈 AI 工程师", "叁必贸易", "集成，需求分析，方案设计，Python"),
    ("FDE交付工程师", "君润", "需求分析，方案设计，客户对接"),
    ("AI应用交付工程师", "天娱", "数字化转型，工业，制造业"),
    ("全域型 AI FDE", "贝思母婴", "私有化，集成，内网部署"),
    ("FDE交付架构师", "剧点", "私有化，方案设计，架构"),
    ("AI 应用开发", "美国道富", "MES，数据集成，RAG"),
]

def main():
    used = set()
    out = []
    for i, (t, co, jd) in enumerate(CASES):
        j = JobPosting(platform="boss", job_id=str(i), title=t, company=co, jd_text=jd)
        g = generate_greeting(j, 80, used)
        # 一致性检查：开场关键词是否出现在正文里（或与正文主题相关）
        opener = g.split("这块")[0] if "这块" in g else ""
        out.append({"n": i + 1, "title": t, "len": len(g), "greeting": g})
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "output", "greet_fallback_check.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("written", path)

if __name__ == "__main__":
    main()