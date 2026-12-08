"""单独验证智联搜索解析（不等待登录）"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.platforms.zhilian import ZhilianAdapter


async def main():
    a = ZhilianAdapter()
    await a.launch()
    try:
        jobs = await a.search_jobs("AI应用开发", city="杭州")
        print(f"解析到 {len(jobs)} 条")
        out = []
        for j in jobs:
            out.append({
                "job_id": j.job_id,
                "title": j.title,
                "company": j.company,
                "salary": j.salary,
                "city": j.city,
                "exp": j.experience,
                "degree": j.degree,
            })
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output", "zhilian_search.json"),
                  "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print("written output/zhilian_search.json")
    finally:
        await a.close()


if __name__ == "__main__":
    asyncio.run(main())