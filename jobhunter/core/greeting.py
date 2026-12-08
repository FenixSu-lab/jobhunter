"""
个性化打招呼语生成器。

设计目标：去 AI 味、按 JD 定制、真人说话口吻。

去 AI 味的具体做法（对照反面教材）：
  ❌ "本人具有10年相关经验，熟练掌握各项技能，期待与贵司共创价值"
     ——书面套话、无 specifics、HR 一眼看出是模板
  ✅ "看了JD里写的私有化部署这块，正好是我这两年在做的事"
     ——口语、有具体点、直接回应JD 里的原话

生成逻辑：
  1. 从 JD 提取"钩子"（JD 里提到的技术/场景词）
  2. 用钩子匹配你的真实经历片段（来自 FDE定位与交付话术手册.md）
  3. 按 JD 类型选择叙事框架
  4. 组装成 2-4 句的口语化招呼语 + 结尾行动句
"""
from __future__ import annotations

import random
import re

from .base import JobPosting
from .config import load_decision

# 简历档案配置（经历素材 / 收尾话术 / 长度上限）
# 换简历只改 config/resumes/<id>.yaml，本文件零改动。
_CFG = load_decision()

# ------------------------------------------------------------------
# 经历素材库（全部来自用户 WorkBuddy/工作提升 目录的真实经历）
# 键=经历标签，值=该经历的口语化讲法
# ------------------------------------------------------------------
EXPERIENCE_BANK: dict[str, list[str]] = {
    "驻场交付": [
        "在非洲某国内政部国家级数据中心驻场过两年多，60来台服务器的集群从调研、设计到部署调优、验收全流程自己走完的。",
        "长期驻场客户现场，在客户自己的环境里按时限把系统做上线，不依赖远程兜底。",
    ],
    "私有化部署": [
        "做的项目基本都是私有化内网部署，数据不出内网这套我熟，包括权限分级和K8s 编排。",
        "内网隔离环境全栈部署过，没用外部托管服务，Docker 加 K8s 那一套都自己搭过。",
    ],
    "RAG知识库": [
        "RAG 知识库我自建过评测集、人工标注标准答案，用 Top3 召回率当验收口径，一路迭代到 85%。",
        "企业内网的知识库我独立从0 建起来并推到全公司400多人注册在用，不是做完就交差。",
    ],
    "Agent编排": [
        "跨系统取数的 Agent 我做过，把模糊的业务提问解析成 SQL 和接口调用，跨 ERP、MES、PLM、CRM 统一取数。",
        "Agent 那块我更关注让模型别在业务库里写错 SQL，靠表结构元信息约束 + 失败场景追问兜底。",
    ],
    "数据集成": [
        "多系统打通我做过 ERP、MES、PLM、CRM 五个系统的数据与流程，终结了各部门并行维护多版本 Excel 的问题。",
        "主数据这块从零建过物料编码规则和SOP 规范，接管过 3 万多条物料主数据。",
    ],
    "工业制造": [
        "我在制造业企业干过 AI 应用的交付，年产值十亿级、出口占比八成那种规模。",
        "线缆制造这个行业我待过四年，MES、PLM 这些系统怎么跑的都熟。",
    ],
    "流程行业": [
        "化妆品这种 GMP 十万级洁净生产环境我待过三年多，AI 输出要能溯源到原始检测记录那种要求我扛过。",
        "强监管行业的 AI 落地我做过，结论必须可回溯是底线。",
    ],
    "自动化采集": [
        "浏览器加移动端的自动化采集系统我独立负责架构，自建代理池轮换IP、破解滑块，连续稳定跑了五年，日均处理数万条。",
        "反爬对抗这块踩过不少坑，代理池、滑块、限频封禁都处理过。",
    ],
    "需求拆解": [
        "我习惯先弄清楚客户原来怎么做、卡在哪，再动手，把模糊需求拆成能交付的模块。",
        "需求访谈这块我做得比较细，能问出客户真正卡住的地方。",
    ],
    "低代码自动化": [
        "用低代码工作流把目标拆解、责任到人、证据回传、自动评分整条流程自动化跑起来过，承接过公司 26 个大目标、113 项整改措施。",
        "流程自动化我做过，不是套模板，是按业务实际卡点设计。",
    ],
}

# 配置优先：简历配置里的素材库覆盖内置默认（换简历即换素材）
if _CFG.experience_bank:
    EXPERIENCE_BANK = _CFG.experience_bank

# 收尾话术与长度上限（同样来自简历配置）
_DEFAULT_CLOSING = {
    "high": "这个方向我有把握，方便聊下吗",
    "medium": "有兴趣可以细聊下",
    "low": "方便的话想了解下团队情况",
}
_CLOSING = {**_DEFAULT_CLOSING, **(_CFG.closing_lines or {})}
_GREETING_MAX = int(_CFG.greeting_max_chars or 100)

# ------------------------------------------------------------------
# JD 钩子 → 经历标签 映射
# ------------------------------------------------------------------
HOOK_MAP: dict[str, list[str]] = {
    "驻场": ["驻场交付"],
    "出差": ["驻场交付"],
    "现场": ["驻场交付"],
    "前线": ["驻场交付"],
    "客户现场": ["驻场交付"],
    "私有化": ["私有化部署"],
    "内网": ["私有化部署"],
    "本地化部署": ["私有化部署"],
    "离线部署": ["私有化部署"],
    "Docker": ["私有化部署"],
    "K8s": ["私有化部署"],
    "容器": ["私有化部署"],
    "RAG": ["RAG知识库"],
    "知识库": ["RAG知识库"],
    "检索增强": ["RAG知识库"],
    "向量": ["RAG知识库"],
    "召回": ["RAG知识库"],
    "Embedding": ["RAG知识库"],
    "Agent": ["Agent编排"],
    "智能体": ["Agent编排"],
    "工作流": ["Agent编排", "低代码自动化"],
    "编排": ["Agent编排"],
    "MCP": ["Agent编排"],
    "Text-to-SQL": ["Agent编排"],
    "ERP": ["数据集成"],
    "MES": ["数据集成", "工业制造"],
    "PLM": ["数据集成", "工业制造"],
    "CRM": ["数据集成"],
    "WMS": ["数据集成"],
    "集成": ["数据集成"],
    "数据中台": ["数据集成"],
    "数字化转型": ["工业制造"],
    "智能制造": ["工业制造"],
    "制造业": ["工业制造"],
    "工业": ["工业制造"],
    "工厂": ["工业制造"],
    "化工": ["流程行业"],
    "医药": ["流程行业"],
    "化妆品": ["流程行业"],
    "GMP": ["流程行业"],
    "需求分析": ["需求拆解"],
    "需求拆解": ["需求拆解"],
    "方案设计": ["需求拆解"],
    "技术方案": ["需求拆解"],
    "POC": ["需求拆解"],
    "Selenium": ["自动化采集"],
    "Appium": ["自动化采集"],
    "爬虫": ["自动化采集"],
    "自动化采集": ["自动化采集"],
    "FastAPI": ["Agent编排"],
    "Python": ["RAG知识库"],
    "SQL": ["数据集成"],
    "大模型应用": ["RAG知识库"],
    "AIGC": ["RAG知识库"],
    "LLM": ["RAG知识库"],
}


# 钩子优先级：越靠前越有"画面感"，越能体现 FDE 差异化
HOOK_PRIORITY = [
    "驻场", "客户现场", "现场", "出差", "前线",
    "私有化", "内网", "本地化部署", "离线部署",
    "数字化转型", "智能制造", "制造业", "工业", "工厂",
    "MES", "ERP", "PLM", "CRM", "WMS", "集成",
    "需求拆解", "需求分析", "方案设计", "POC",
    "RAG", "知识库", "检索增强", "召回", "Embedding",
    "Agent", "智能体", "Text-to-SQL", "工作流", "编排", "MCP",
    "GMP", "化工", "医药", "化妆品",
    "Python", "FastAPI", "SQL", "大模型应用", "LLM", "AIGC",
    "Selenium", "Appium", "爬虫", "自动化采集",
    "Docker", "K8s", "容器",
]


# 经历标签 -> 开场用的自然关键词（兜底挑素材时，让开场跟着素材走，避免"说A讲B"）
TAG_TO_OPENER = {
    "驻场交付": "客户现场驻场",
    "私有化部署": "私有化部署",
    "RAG知识库": "RAG 知识库",
    "Agent编排": "Agent 与跨系统取数",
    "数据集成": "多系统集成",
    "工业制造": "制造业数字化",
    "流程行业": "强监管行业的 AI 落地",
    "自动化采集": "自动化采集",
    "需求拆解": "需求拆解",
    "低代码自动化": "流程自动化",
}


def extract_hooks(jd_text: str) -> list[str]:
    """从 JD 里提取命中的钩子，按优先级排序（越有画面感的越靠前）"""
    if not jd_text:
        return []
    low = jd_text.lower()
    hits = []
    for kw in HOOK_PRIORITY:
        if kw.lower() in low and kw not in hits:
            hits.append(kw)
    return hits


def pick_experience(tags: list[str], used: set[str]) -> tuple[str, str] | None:
    """从素材库挑一条未用过的真实经历"""
    for tag in tags:
        if tag in EXPERIENCE_BANK and tag not in used:
            used.add(tag)
            line = random.choice(EXPERIENCE_BANK[tag])
            return tag, line
    return None


# ------------------------------------------------------------------
# 结尾行动句（按岗位类型分档，不搞"期待回复"那套虚的）
# ------------------------------------------------------------------
def closing_line(score: int) -> str:
    # 短句收尾，符合 BOSS「请简短描述您的问题」的输入框定位
    if score >= 70:
        return _CLOSING["high"]
    if score >= 50:
        return _CLOSING["medium"]
    return _CLOSING["low"]


def generate_greeting(job: JobPosting, score: int = 50, used: set[str] | None = None) -> str:
    """生成个性化招呼语。

    优先使用 【JD 结构分析】结果（job.raw["jd_analysis"]）：
      1. 分析阶段已把 JD 拆成能力维度 + 需求原句（文本经过清洗，去掉了
         BOSS 注入的 noise 和兼容汉字污染）
      2. 用排名最靠前的维度去匹配真实经历素材
      3. 开场引用该维度在 JD 中真实出现的词，杜绝"JD 没提却说看了再谈"
    没有分析结果时，退回关键词钩子（兼容旧数据）。
    """
    if used is None:
        used = set()

    jd = job.jd_text or ""
    title = job.title or ""
    analysis = (job.raw or {}).get("jd_analysis") if isinstance(job.raw, dict) else None

    picked: list[tuple[str, str]] = []
    opener = ""

    # ============ 路径 A：有 JD 分析结果（推荐） ============
    if analysis and analysis.get("dimensions"):
        from .jd import DIMENSION_TO_EXPERIENCE, pick_opener_keyword

        dims = analysis["dimensions"]
        # 按加权相关度依次尝试匹配未用过的素材
        for d in dims:
            tag = DIMENSION_TO_EXPERIENCE.get(d["dim"])
            if not tag:
                continue
            got = pick_experience([tag], used)
            if got:
                picked.append(got)
                opener = f"看了 JD 里{pick_opener_keyword(d, jd)}这块，"
                break

        # 若首选维度素材都用过了，继续往后找
        if not picked:
            for d in dims:
                tag = DIMENSION_TO_EXPERIENCE.get(d["dim"])
                if not tag:
                    continue
                got = pick_experience([tag], used)
                if got:
                    picked.append(got)
                    opener = f"看了 JD 里{pick_opener_keyword(d, jd)}这块，"
                    break

    # ============ 路径 B：无分析结果，退回关键词钩子 ============
    if not picked:
        hooks = extract_hooks(jd) or extract_hooks(title)
        tags: list[str] = []
        for h in hooks:
            for t in HOOK_MAP.get(h, []):
                if t not in tags:
                    tags.append(t)
        if not tags:
            tags = ["RAG知识库", "数据集成"]
        for t in tags:
            got = pick_experience([t], used)
            if got:
                picked.append(got)
            if len(picked) >= 2:
                break

    # 兜底 1：从整个素材库找还没用过的
    if not picked:
        for t in EXPERIENCE_BANK:
            if t in used:
                continue
            got = pick_experience([t], used)
            if got:
                picked.append(got)
                break
    # 兜底 2：全库用过一轮，清空允许复用
    if not picked:
        used.clear()
        for t in EXPERIENCE_BANK:
            got = pick_experience([t], used)
            if got:
                picked.append(got)
                break

    # 开场兜底
    if not opener:
        picked_tag = picked[0][0] if picked else None
        if picked_tag:
            opener = f"看了 JD 里{TAG_TO_OPENER.get(picked_tag, picked_tag)}这块，"
        else:
            opener = f"{job.title}这个方向，"

    body_text = " ".join(line for _, line in picked) if picked else ""
    if not body_text:
        body_text = "这块我之前做过几个类似的项目，可以细说。"

    close = closing_line(score)
    msg = f"{opener}{body_text}{close}"

    # 长度控制：按完整句子拼接，绝不硬截断
    if len(msg) > _GREETING_MAX and picked:
        msg = f"{opener}{picked[0][1]}{close}"
    if len(msg) > _GREETING_MAX and picked:
        first = picked[0][1]
        sents = [s for s in re.split(r"(?<=[。！？；])", first) if s.strip()]
        budget = max(30, _GREETING_MAX - len(opener) - len(close))
        kept = ""
        for s in sents:
            if len(kept) + len(s) <= budget:
                kept += s
            else:
                break
        if not kept:
            parts = [p for p in re.split(r"(?<=[，,])", sents[0] if sents else first) if p.strip()]
            kept = parts[0] if parts else (sents[0] if sents else first)
        msg = f"{opener}{kept}{close}"

    return msg


# ------------------------------------------------------------------
# 批量预览（用于人工审校，避免直接投出去）
# ------------------------------------------------------------------
def preview_greetings(jobs: list[JobPosting], score_map: dict[str, int]) -> list[tuple[str, str]]:
    """批量生成招呼语，共享 used 集合避免同批次素材重复"""
    used: set[str] = set()
    out = []
    for j in jobs:
        s = score_map.get(j.job_id, 50)
        out.append((j.title, generate_greeting(j, s, used)))
    return out


def make_message_factory(score_map: dict[str, int]):
    """返回 message_for 工厂函数：每次调用生成一条不重复的招呼语。

    用于 greet_batch —— 保证同一批次内招呼语有差异化。
    """
    used: set[str] = set()

    def factory(job: JobPosting) -> str:
        return generate_greeting(job, score_map.get(job.job_id, 50), used)

    return factory


def reload_resume() -> None:
    """重新加载简历配置（供 CLI --resume 切换简历档案）"""
    global _CFG, _CLOSING, _GREETING_MAX
    _CFG = load_decision()
    if _CFG.experience_bank:
        EXPERIENCE_BANK.clear()
        EXPERIENCE_BANK.update(_CFG.experience_bank)
    _CLOSING = {**_DEFAULT_CLOSING, **(_CFG.closing_lines or {})}
    _GREETING_MAX = int(_CFG.greeting_max_chars or 100)