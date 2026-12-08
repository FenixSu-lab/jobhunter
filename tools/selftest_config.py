"""配置驱动改造后的回归自检（不启动浏览器、不写库）。"""
import sys

sys.path.insert(0, ".")

from jobhunter.core.base import JobPosting
from jobhunter.core.config import load_decision
from jobhunter.core.scoring import PROFILE, score_job

JD_AI = (
    "负责企业知识库与 RAG 应用落地，基于大模型做 Agent 编排，"
    "私有化部署交付，需驻场客户现场，熟悉 Python、FastAPI、SQL、K8s。"
)


def mk(title, jd=JD_AI, company="某公司"):
    return JobPosting(
        platform="test", job_id=title, title=title, company=company,
        salary="20-30K", city="杭州", experience="3-5年", degree="本科",
        jd_text=jd, url="", raw={"jd_verified": True},
    )


cases = [
    # (标题, 期望优先级, 说明)
    ("AI应用开发工程师", "HIGH", "正常命中"),
    ("大模型应用交付工程师", "HIGH", "正常命中"),
    ("数据分析工程师", "HIGH", "用户能力范围内，JD有AI信号应放行"),
    ("ETL开发工程师", "HIGH", "用户能力范围内"),
    ("运维工程师", "HIGH", "用户能力范围内"),
    ("测试开发工程师", "HIGH", "用户能力范围内"),
    ("SRE", "HIGH", "用户能力范围内"),
    ("AI产品经理", "SKIP", "用户明确不投产品经理"),
    ("AI算法工程师", "SKIP", "能力边界外"),
    ("模型训练工程师", "SKIP", "能力边界外"),
    ("嵌入式AI工程师", "SKIP", "能力边界外"),
    ("Java开发（AI应用）", "SKIP", "非本人技术栈"),
    ("AI训练师", "SKIP", "非技术岗"),
    ("2027届AI应用开发", "SKIP", "校招"),
    ("AI应用开发实习生", "SKIP", "实习"),
    ("AI销售经理", "SKIP", "非技术岗"),
]

fail = 0
for title, expect, note in cases:
    s = score_job(mk(title))
    ok = s.priority == expect or (expect == "HIGH" and s.priority in ("HIGH", "MEDIUM"))
    if not ok:
        fail += 1
    print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | {title:22s} | {note}"
          f" | {s.reasons[0][:28]}")

# 无 AI 信号的数据分析岗：正向闸门应拦掉
s = score_job(mk("数据分析工程师", jd="负责报表开发、数据清洗、指标体系维护，熟练使用 Excel 与 SQL。"))
ok = s.priority == "SKIP"
fail += 0 if ok else 1
print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | 数据分析（无AI信号） | 正向闸门")

# ERP/OA 运维岗：只有「实施交付」没有 AI，应拦掉
s = score_job(mk(
    "信息化开发工程师",
    jd="负责ERP系统运维、接口开发、OA与钉钉维护、帆软报表开发，"
       "要求熟悉前端ExtJS与MVC架构，有实施交付经验。",
))
ok = s.priority == "SKIP"
fail += 0 if ok else 1
print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | ERP运维（无AI） | 强正向闸门")

# email/maintain/detail 里的 "ai" 不能被当成 AI 信号
s = score_job(mk(
    "信息化开发工程师",
    jd="负责 email 系统维护，maintain 现有服务，detail 见附件，"
       "要求有实施交付经验，熟悉 OA 与报表。",
))
ok = s.priority == "SKIP"
fail += 0 if ok else 1
print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | email/maintain | AI 词边界")

# 用 AI 工具辅助写代码 ≠ 做 AI 应用
s = score_job(mk(
    "erp开发工程师",
    jd="基于ERP做功能开发与维护，结合AI工具辅助代码编写、调试、测试，"
       "要求3年以上全栈开发经验，熟悉前端、后端与数据库。",
))
ok = s.priority == "SKIP"
fail += 0 if ok else 1
print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | ERP+AI工具 | 用AI≠做AI")

# JD 主技术栈是 Java 且不提 Python -> 排除
s = score_job(mk(
    "全栈开发工程师",
    jd="负责业务系统全栈开发（Java后端+前端），熟练使用AI编程助手，"
       "主导需求分析、技术方案、CI/CD发布，结合AI数据分析做智能决策。",
))
ok = s.priority == "SKIP"
fail += 0 if ok else 1
print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | Java全栈 | JD技术栈过滤")

# Java + Python 双栈（AI 应用）应放行
s = score_job(mk(
    "AI应用开发工程师",
    jd="基于大模型做 RAG 知识库与 Agent 应用，Python 为主，"
       "部分存量服务使用 Java，私有化部署交付。",
))
ok = s.priority in ("HIGH", "MEDIUM")
fail += 0 if ok else 1
print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | Java+Python AI | 双栈放行")

# JD 过短
s = score_job(mk("AI应用开发", jd="招人"))
ok = s.priority == "SKIP"
fail += 0 if ok else 1
print(f"{'PASS' if ok else 'FAIL'} | {s.priority:6s} {s.score:3d} | AI应用开发（JD过短） | JD质量闸门")

# 配置来源自检
cfg = load_decision("zhilian")
print("\n--- 配置来源 ---")
print("resume_id:", cfg.resume_id)
print("platform layout:", cfg.platform.get("layout"))
print("exclusions:", len(PROFILE["能力边界外"]), "/", len(PROFILE["技术栈外"]))
print("signals:", len(PROFILE["AI应用信号"]), "dims:", len(PROFILE["核心能力"]))
print("limits:", cfg.limits)
print("\nRESULT:", "ALL PASS" if fail == 0 else f"{fail} FAILED")
