"""评分规则单测：经验年限放宽、语言要求、算法/校招排除"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobhunter.core.base import JobPosting
from jobhunter.core.scoring import rank_jobs, summarize

CASES = [
    # 1 工业制造 + FDE 主场 -> HIGH
    dict(job_id="1", title="AI智能体应用开发工程师（工业制造方向）", company="远东工业",
         experience="5-10年", degree="本科",
         jd_text="工业制造客户现场驻场交付，私有化内网部署，MES/ERP集成，Python，RAG知识库"),
    # 2 FDE 本色 -> HIGH
    dict(job_id="2", title="FDE前线部署工程师", company="某科技",
         experience="5-10年", degree="本科",
         jd_text="驻场客户现场，私有化部署，需求访谈，RAG知识库，FastAPI，K8s，ERP集成"),
    # 3 技术强但无 FDE 场景 -> MEDIUM
    dict(job_id="3", title="AI应用开发工程师-Agent", company="某互联网",
         experience="5-10年", degree="本科",
         jd_text="大模型应用开发，Agent编排，Python，FastAPI，SQL，负责业务系统集成与交付。"),
    # 4 实习生 -> SKIP
    dict(job_id="4", title="AI应用开发实习生", company="某公司",
         experience="在校/应届", degree="本科", jd_text="AI应用开发实习生，表现优秀可转正"),
    # 5 算法微调 -> SKIP
    dict(job_id="5", title="大模型算法工程师（微调方向）", company="某AI",
         experience="3-5年", degree="硕士", jd_text="LoRA SFT RLHF 模型微调，CUDA 推理加速"),
    # 6 要求硕士 -> SKIP
    dict(job_id="6", title="AI平台架构师", company="某大厂",
         experience="5-10年", degree="硕士", jd_text="AI平台架构，私有化部署，Python，RAG"),
    # 7 【改】经验不限 不应再被 SKIP，应正常打分
    dict(job_id="7", title="FDE交付工程师", company="某科技",
         experience="经验不限", degree="本科",
         jd_text="经验不限。负责客户现场驻场交付，私有化部署，RAG知识库，Python，负责系统集成。"),
    # 8 流程行业 -> HIGH
    dict(job_id="8", title="AI应用开发工程师（医药/化妆品方向）", company="某制药",
         experience="5-10年", degree="本科",
         jd_text="GMP 医药行业知识库，RAG检索增强，Python，数据集成，Selenium自动化采集"),
    # 9 Java 方向 -> LOW
    dict(job_id="9", title="高级后端开发工程师", company="某银行",
         experience="5-10年", degree="本科", jd_text="微服务，Spring Cloud，银行核心系统开发，负责高并发服务端平台建设。"),
    # 10 销售岗 -> SKIP
    dict(job_id="10", title="销售经理（制造业数字化）", company="某制造",
         experience="5-10年", degree="本科",
         jd_text="制造业数字化转型，客户现场出差，私有化部署，ERP集成，销售"),
    # 11 【新增】英语口语流利 -> SKIP
    dict(job_id="11", title="AI FDE（海外客户）", company="某外企",
         experience="5-10年", degree="本科",
         jd_text="负责海外客户FDE交付，要求英语口语流利，能直接与客户沟通，私有化部署，RAG"),
    # 12 【新增】1-3年 经验不应 SKIP
    dict(job_id="12", title="AI应用开发工程师", company="某创业",
         experience="1-3年", degree="本科",
         jd_text="1-3年经验。负责AI应用开发，Agent编排，Python，RAG知识库，参与业务系统集成与交付。"),
    # 13 【新增】校招 -> SKIP
    dict(job_id="13", title="AI应用开发（校园招聘）", company="某大厂",
         experience="应届", degree="本科", jd_text="校园招聘，2027届毕业生，AI应用开发"),
]

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    jobs = [JobPosting(platform="boss", url="", **c) for c in CASES]
    scored = rank_jobs(jobs)
    print(summarize(scored))

    by_id = {s.job.job_id: s for s in scored}
    checks = [
        ("1", "HIGH", "工业制造+FDE"),
        ("2", "HIGH", "FDE本色"),
        ("3", "MEDIUM", "技术强无FDE场景"),
        ("4", "SKIP", "实习生"),
        ("5", "SKIP", "算法微调"),
        ("6", "SKIP", "要求硕士"),
        ("7", "HIGH", "经验不限→不再排除"),
        ("8", "HIGH", "流程行业"),
        ("9", "SKIP", "非AI方向"),
        ("10", "SKIP", "销售岗"),
        ("11", "SKIP", "英语口语要求"),
        ("12", "MEDIUM", "1-3年→不再排除"),
        ("13", "SKIP", "校招"),
    ]
    print("\n" + "=" * 66)
    ok_all = True
    for jid, expect, desc in checks:
        got = by_id[jid].priority
        ok = got == expect
        ok_all = ok_all and ok
        print(f"  {'PASS' if ok else 'FAIL'} | {jid:>2} {desc:<20} 期望={expect:<6} 实际={got:<6} 分数={by_id[jid].score}")
    print("\n" + ("全部通过" if ok_all else "存在失败用例"))
