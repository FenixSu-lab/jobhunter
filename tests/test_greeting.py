"""招呼语生成器测试：验证个性化程度与去AI味"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jobhunter.core.base import JobPosting
from jobhunter.core.greeting import generate_greeting, extract_hooks

CASES = [
    JobPosting(platform="boss", job_id="1", title="AI智能体应用开发工程师（工业制造方向）",
               company="远东工业", jd_text="负责工业制造客户的AI应用落地，支持客户现场驻场交付，"
               "要求私有化内网部署，熟悉MES/ERP系统集成，Python开发，Agent编排，RAG知识库"),
    JobPosting(platform="boss", job_id="2", title="FDE前线部署工程师",
               company="某科技", jd_text="负责客户现场驻场，将模糊需求转化为技术方案，"
               "完成POC原型开发与私有化部署，FastAPI搭建服务接口，RAG知识库全链路落地"),
    JobPosting(platform="boss", job_id="3", title="AI应用开发工程师-Agent",
               company="某互联网", jd_text="负责大模型Agent应用开发，Text-to-SQL跨系统取数，"
               "接入ERP/MES等业务系统，Python 10年以上，熟悉Agent编排与工作流"),
    JobPosting(platform="boss", job_id="4", title="AI 应用开发",
               company="美国道富", jd_text="MES系统对接，Python开发，数据集成，RAG检索增强，"
               "大模型应用落地，私有化部署"),
]

# AI 味黑名单（出现即不合格）
AI_SMELL = [
    "本人具有", "期待与贵司", "希望贵司", "现诚聘", "具有多年相关经验",
    "熟练掌握各项技能", "积极参与", "岗位职责", "任职要求",
    "我非常", "强烈希望", "第一时间的反馈", "期待您的回复",
]

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    print("=" * 70)
    print("招呼语生成测试（评分决定结尾语气）")
    print("=" * 70)

    all_ok = True
    for score in (80, 65, 45):
        print(f"\n【评分档位 {score}】\n")
        for job in CASES:
            hooks = extract_hooks(job.jd_text)
            g = generate_greeting(job, score)
            print(f"职位: {job.title}  [{job.company}]")
            print(f"  钩子: {hooks[:5]}")
            print(f"  招呼语: {g}")
            # 去AI味检查
            smelly = [w for w in AI_SMELL if w in g]
            if smelly:
                print(f"  [!] 检测到 AI 味词: {smelly}")
                all_ok = False
            # 长度检查
            if len(g) > 150:
                print(f"  [!] 过长({len(g)}字)")
                all_ok = False
            print()

    print("=" * 70)
    print("去AI味检查:", "通过" if all_ok else "存在问题")