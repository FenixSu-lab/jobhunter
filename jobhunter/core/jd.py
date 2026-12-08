"""
JD 文本清洗与结构分析。

为什么需要这一层（实测发现，见 docs/DECISIONS.md 决策 15）：
BOSS直聘 对 JD 正文做了两类反爬处理：
  1. 注入噪声词："来自BOSS直聘"、"kanzhun"（甚至插在词中间，如「方kanzhun案」）
  2. 用兼容汉字替换常用字：⽅/⼀/⼯/⾼（U+2F00 区）而非 方/一/工/高
不做清洗时，关键词匹配会大量漏判（"方案设计" 无法匹配 "⽅案设计"）。

同时，详情页的 `.job-sec-text` 可能有 2 个元素（职位描述 + 公司介绍），
必须只取第一个，否则公司简介会污染 JD 分析。
"""
from __future__ import annotations

import re
import unicodedata

# BOSS 注入的噪声词
NOISE_TOKENS = [
    "来自BOSS直聘", "来自boss直聘", "BOSS直聘", "kanzhun", "KANZHUN",
    "boss直聘", "看准网",
]

# 零宽字符
ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\ufeff"), None)

# 需求句式指标（用于筛出"要求类"句子）
REQ_MARKERS = [
    "负责", "要求", "熟悉", "精通", "具备", "掌握", "了解", "经验",
    "参与", "设计", "落地", "部署", "开发", "搭建", "对接", "集成",
    "本科", "年以上", "优先", "能力", "职责",
    # 英文 JD（外企/跨境岗位）
    "responsibilit", "requirement", "qualification", "experience", "proficient",
    "familiar", "ability", "must", "preferred", "years", "degree", "bachelor",
    "master", "design", "develop", "deploy", "build", "integrat",
]


def split_sentences(text: str) -> list[str]:
    """按中英文句末标点 + 编号 + 换行切分句子"""
    if not text:
        return []
    # 中文编号条目（1. 2) 一、）前加换行
    t = re.sub(r"(?<=[。；;\n])\s*(?=\d+[.、)])", "\n", text)
    # 英文句末 ". " / "! " / "? "（后面跟大写字母或中文）
    t = re.sub(r"(?<=[.!?])\s+(?=[A-Z\u4e00-\u9fff])", "\n", t)
    parts = re.split(r"[。；;\n]+", t)
    return [p.strip() for p in parts if len(p.strip()) >= 6]


def clean_jd(text: str) -> str:
    """清洗 JD：去噪声词、统一兼容汉字、去零宽字符、压缩空白。"""
    if not text:
        return ""
    s = text.translate(ZERO_WIDTH)
    # NFKC 把 ⽅→方、⼀→一、⼯→工、⾼→高 这类兼容汉字归一化
    s = unicodedata.normalize("NFKC", s)
    for tok in NOISE_TOKENS:
        s = s.replace(tok, "")
    # 去掉残留的连写噪声（如 "方kanzhun案" 清完变成正常词；保险起见再清一次大小写变体）
    s = re.sub(r"kanzhun", "", s, flags=re.IGNORECASE)
    # 合并多余空白
    s = re.sub(r"[ \t\u3000]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


# ----------------------------------------------------------------------
# 能力维度词表：用于把 JD 需求句映射到"我有什么"
# 与 scoring.PROFILE 保持一致的语义，但这里更细，用于生成话术
# ----------------------------------------------------------------------
DIMENSION_KEYWORDS: dict[str, list[str]] = {
    "现场交付": ["驻场", "客户现场", "出差", "前线", "现场问题", "交付验收", "上线",
             "onsite", "on-site", "customer site", "travel", "field deployment"],
    "需求与方案": ["需求调研", "需求分析", "方案设计", "解决方案", "技术方案", "评审", "售前", "POC", "概念验证",
               "solution design", "solution architecture", "requirement gathering", "proof of concept"],
    "私有化部署": ["私有化", "内网", "本地化部署", "离线部署", "信创", "隔离环境", "数据不出",
               "on-premise", "on-prem", "private deployment", "self-hosted", "air-gapped"],
    "RAG知识库": ["RAG", "知识库", "检索增强", "向量", "召回", "embedding", "重排",
              "retrieval", "knowledge base", "vector database"],
    "Agent编排": ["Agent", "智能体", "工作流", "编排", "MCP", "工具调用", "Skill", "多Agent",
              "agentic", "orchestration", "tool calling", "multi-agent", "function calling"],
    "系统集成": ["集成", "对接", "ERP", "MES", "PLM", "CRM", "WMS", "API", "连接器", "异构",
             "integration", "integrate", "connector", "rest api", "third-party"],
    "数据与SQL": ["SQL", "数据建模", "数仓", "ETL", "大数据", "数据分析", "指标",
              "data pipeline", "data model", "data warehouse", "analytics"],
    "Python后端": ["Python", "FastAPI", "Django", "后端", "服务端", "接口开发",
               "backend", "back-end", "restful"],
    "部署运维": ["Docker", "K8s", "Kubernetes", "Linux", "容器", "CI/CD", "运维", "监控",
             "container", "observability", "monitoring"],
    "行业经验": ["制造", "工业", "工厂", "化工", "医药", "化妆品", "GMP", "能源", "零售", "电商",
             "manufactur", "industrial", "pharma", "retail", "e-commerce", "finance"],
    "团队与培训": ["带教", "团队", "培训", "讲解", "宣讲", "管理", "赋能",
              "mentor", "training", "team lead", "stakeholder"],
    "自动化": ["自动化", "爬虫", "Selenium", "RPA", "采集",
            "automation", "selenium", "scraping", "rpa"],
}

# 维度 -> 可用于话术的真实经历标签（与 greeting.EXPERIENCE_BANK 的键一致）
DIMENSION_TO_EXPERIENCE = {
    "现场交付": "驻场交付",
    "需求与方案": "需求拆解",
    "私有化部署": "私有化部署",
    "RAG知识库": "RAG知识库",
    "Agent编排": "Agent编排",
    "系统集成": "数据集成",
    "数据与SQL": "数据集成",
    "Python后端": "Agent编排",
    "部署运维": "私有化部署",
    "行业经验": "工业制造",
    "团队与培训": "低代码自动化",
    "自动化": "自动化采集",
}

# 维度权重：不能只按"出现次数"排序。
# 对 FDE / AI应用交付岗，"现场交付、需求方案、私有化、RAG、Agent" 才是核心差异点；
# "团队与培训" 出现再多也只是加分项，不该抢开场。
DIMENSION_WEIGHT = {
    "现场交付": 1.6,
    "需求与方案": 1.5,
    "私有化部署": 1.5,
    "RAG知识库": 1.4,
    "Agent编排": 1.4,
    "系统集成": 1.25,
    "部署运维": 1.15,
    "数据与SQL": 1.1,
    "行业经验": 1.2,
    "Python后端": 1.0,
    "自动化": 0.9,
    "团队与培训": 0.55,
}

# 不适合作为开场词（太泛，HR 看了没有信息量）
GENERIC_OPENER = {
    "团队", "管理", "培训", "对接", "后端", "开发", "能力", "经验",
    "优先", "负责", "要求", "上线", "集成", "服务端", "接口开发",
    "API", "SQL", "Linux", "数据库",
}


def pick_opener_keyword(dim: dict, jd_text: str) -> str:
    """从维度关键词里挑一个"具体且确实出现在 JD 中"的词作为开场。

    优先级：业务场景词（4 字以上）> 3 字词 > 维度名本身。
    若挑出来的都是泛词（如 API/集成/对接），直接用维度名，
    例如「看了 JD 里系统集成这块」比「看了 JD 里 API 这块」自然得多。
    """
    kws = [k for k in dim.get("keywords", []) if k in jd_text]
    if not kws:
        return dim["dim"]

    def score(k: str) -> int:
        s = 0
        if k in GENERIC_OPENER:
            s -= 10
        if len(k) >= 4:
            s += 4
        elif len(k) == 3:
            s += 2
        if any(t in k for t in ("私有化", "方案", "知识库", "Agent", "RAG",
                                "集成", "部署", "驻场", "客户", "交付", "需求")):
            s += 5
        return s

    kws.sort(key=lambda k: (-score(k), -len(k)))
    return kws[0] if score(kws[0]) > 0 else dim["dim"]


def _tidy_requirement(s: str) -> str:
    """去掉需求句开头的编号/小标题噪声，让句子可读。"""
    s = re.sub(
        r"^\s*(你要做的事|你交付后[^，。]*|岗位职责|工作职责|职位描述|任职要求|"
        r"任职资格|岗位要求|职责描述|加分项|我们期待你具备|资格要求|岗位使命)\s*[:：]?\s*",
        "", s,
    )
    s = re.sub(r"^\s*\d+\s*[.、)）]\s*", "", s)
    s = re.sub(r"^\s*[一二三四五六七八九十]+\s*[、.)）]\s*", "", s)
    s = re.sub(r"^\s*[-•·*]\s*", "", s)
    s = re.sub(r"^\s*\d+(\.\d+)+\s*", "", s)
    return s.strip()


def analyze_jd(text: str, top_n: int = 20) -> dict:
    """分析 JD：清洗 -> 分句 -> 匹配能力维度 -> 抽出最相关的需求句。

    返回：
        {
          "clean_text": str,          # 清洗后的 JD
          "dimensions": [              # 按相关度排序的能力维度
             {"dim": "私有化部署", "hits": 3, "keywords": ["私有化","内网"],
              "sentences": ["...上下文原句..."]}
          ],
          "requirements": [str],       # 抽出的需求句（按相关度）
          "must_have": [str],          # 硬性条件（学历/年限）
        }
    """
    clean = clean_jd(text)
    sents = split_sentences(clean)

    dim_stats: dict[str, dict] = {}
    for sent in sents:
        low = sent.lower()
        for dim, kws in DIMENSION_KEYWORDS.items():
            hit_kws = [k for k in kws if k.lower() in low]
            if not hit_kws:
                continue
            st = dim_stats.setdefault(
                dim, {"dim": dim, "hits": 0, "keywords": [], "sentences": []}
            )
            st["hits"] += len(hit_kws)
            for k in hit_kws:
                if k not in st["keywords"]:
                    st["keywords"].append(k)
            if sent not in st["sentences"]:
                st["sentences"].append(sent)

    dims = sorted(
        dim_stats.values(),
        key=lambda x: -(x["hits"] * DIMENSION_WEIGHT.get(x["dim"], 1.0)),
    )

    # 抽需求句：含需求指标 + 命中能力维度越多的优先
    scored_sents = []
    for sent in sents:
        if not any(m in sent for m in REQ_MARKERS):
            continue
        hits = sum(1 for kws in DIMENSION_KEYWORDS.values()
                   for k in kws if k.lower() in sent.lower())
        if hits:
            scored_sents.append((hits, len(sent), sent))
    scored_sents.sort(key=lambda x: (-x[0], x[1]))
    requirements = []
    for _, _, s in scored_sents:
        s2 = _tidy_requirement(s)
        if len(s2) >= 8 and s2 not in requirements:
            requirements.append(s2)
        if len(requirements) >= top_n:
            break

    # 硬性条件
    must = []
    for sent in sents:
        if re.search(r"(本科|硕士|博士|大专|年以上|应届|年龄|\d+\s*[-~]\s*\d+\s*年)", sent):
            s2 = _tidy_requirement(sent)
            if s2 not in must:
                must.append(s2)
    return {
        "clean_text": clean,
        "dimensions": dims[:8],
        "requirements": requirements,
        "must_have": must[:8],
        "sent_count": len(sents),
        "all_sentences": sents,  # 保留全部原句，便于追溯完整性
    }


def top_dimensions(analysis: dict, n: int = 3) -> list[str]:
    """取前 n 个能力维度名"""
    return [d["dim"] for d in (analysis.get("dimensions") or [])[:n]]