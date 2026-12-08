"""
岗位匹配与优先级评分引擎。

★ 决策规则不写在代码里 ★
所有排除项、正向信号、维度权重、阈值都来自 config/profile.yaml，
本文件只负责"执行"。

改规则 -> 改 config/profile.yaml，代码零改动。
换简历 -> 改 config/resumes/<id>.yaml。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .base import JobPosting
from .config import load_decision

# ----------------------------------------------------------------------
# 从配置构建运行期画像（import 时加载一次；需要热更新调用 config.reload_config）
# ----------------------------------------------------------------------
_DEC = load_decision()


def _build_profile(cfg) -> dict:
    """把 DecisionConfig 转成评分用的扁平结构"""
    dims = cfg.scoring_dimensions  # {group: {label: {weight, keywords, ...}}}

    def group(name: str) -> dict:
        out = {}
        for label, spec in (dims.get(name) or {}).items():
            if isinstance(spec, dict):
                out[label] = (int(spec.get("weight", 0)), list(spec.get("keywords") or []))
        return out

    return {
        "核心能力": group("核心能力"),
        "FDE稀缺能力": group("FDE稀缺能力"),
        "行业背景": group("行业背景"),
        "技术补充": group("技术补充"),
        # 排除项
        "能力边界外": cfg.capability_exclusions,
        "技术栈外": cfg.stack_exclusions,
        "岗位类型不符": cfg.non_technical_titles,
        "经验不符": cfg.entry_level_markers,
        "学历不符": cfg.education_exclusions,
        "语言不符": cfg.language_exclusions,
        "AI应用信号": cfg.positive_signals,
        # 质量与阈值
        "jd_quality": cfg.jd_quality,
        "thresholds": cfg.thresholds,
        "salary_floor_k": cfg.salary_floor_k,
        "jd_stack_exclusions": cfg.jd_stack_exclusions,
    }


PROFILE = _build_profile(_DEC)

# 扁平化维度词表
_FLAT = [
    (w, kw, group)
    for group in ("核心能力", "FDE稀缺能力", "行业背景", "技术补充")
    for label, (w, kws) in (PROFILE.get(group) or {}).items()
    for kw in kws
]


def rebuild() -> None:
    """配置变更后重建运行期画像（供 CLI --resume / 热更新使用）"""
    global _DEC, PROFILE, _FLAT
    _DEC = load_decision()
    PROFILE = _build_profile(_DEC)
    _FLAT = [
        (w, kw, group)
        for group in ("核心能力", "FDE稀缺能力", "行业背景", "技术补充")
        for label, (w, kws) in (PROFILE.get(group) or {}).items()
        for kw in kws
    ]

GROUP_LABEL = {
    "核心能力": "核心能力",
    "FDE稀缺能力": "FDE能力",
    "行业背景": "行业匹配",
    "技术补充": "技术补充",
}


@dataclass
class ScoredJob:
    job: JobPosting
    score: int
    reasons: list[str] = field(default_factory=list)
    priority: str = "SKIP"  # HIGH / MEDIUM / LOW / SKIP

    def __str__(self) -> str:
        return (
            f"[{self.priority}] {self.score}分 | {self.job.title} | "
            f"{self.job.company} | {self.job.salary} | {self.job.city}\n"
            f"      理由: {'; '.join(self.reasons)}"
        )


def _text_of(job: JobPosting) -> str:
    parts = [job.title, job.company, job.city, job.jd_text, job.salary,
             job.experience, job.degree]
    tags = " ".join(job.tags or [])
    raw = job.raw.get("text", "") if isinstance(job.raw, dict) else ""
    return " ".join(str(p) for p in parts) + " " + tags + " " + str(raw)


def _skip(job, reason: str) -> ScoredJob:
    return ScoredJob(job, 0, [reason], "SKIP")


def term_hit(term: str, text: str) -> bool:
    """术语匹配：纯英文术语按单词边界，避免 Java 命中 JavaScript。"""
    if not term:
        return False
    if re.fullmatch(r"[A-Za-z0-9+#.\-]+", term):
        return bool(re.search(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])",
                              text, re.IGNORECASE))
    return term.lower() in text.lower()


def has_ai_signal(text: str, signals: list[str]) -> bool:
    """AI 信号匹配。

    两个关键点：
      - 中文 JD 常写「AI 应用」带空格，匹配时压缩空白再比一次
      - 只认"做 AI 应用"的信号；「AI 工具辅助写代码」不算（那是用 AI，不是做 AI）
    """
    if not text:
        return False
    low = text.lower()
    low_ns = re.sub(r"\s+", "", low)
    for s in signals:
        sl = s.lower()
        if sl.upper() == "AI":
            if re.search(r"(?<![a-z])ai(?![a-z])", low):
                return True
        elif sl in low or sl in low_ns:
            return True
    return False


_TITLE_AI_HINTS = [
    "人工智能", "大模型", "LLM", "Agent", "智能体", "RAG",
    "知识库", "AIGC", "生成式", "机器学习", "数字化", "企业信息化",
    "系统实施", "项目交付", "ERP", "MES", "PLM", "CRM",
]
_TITLE_DELIVERY_HINTS = [
    "全栈", "应用开发", "解决方案", "交付", "实施", "架构师", "专家",
]


def title_priority(job: JobPosting) -> int:
    """标题相关度（用于抓 JD 时优先抓最像 AI 应用岗的，省额度）。"""
    t = (job.title or "").lower()
    s = 0
    for kw in _TITLE_AI_HINTS:
        if kw.lower() in t:
            s += 3
    if re.search(r"(?<![a-z])ai(?![a-z])", t):
        s += 3
    for kw in _TITLE_DELIVERY_HINTS:
        if kw.lower() in t:
            s += 1
    return s


def title_reject_reason(job: JobPosting) -> str | None:
    """只按标题做的轻量排除（不抓 JD 就能判断），用于节省抓取额度。"""
    title_low = (job.title or "").lower()
    for kw in PROFILE.get("岗位类型不符", []):
        if kw.lower() in title_low:
            return f"非技术岗({kw})"
    for kw in PROFILE.get("能力边界外", []) + PROFILE.get("技术栈外", []):
        if kw.lower() in title_low:
            return f"岗位方向不符({kw})"
    for kw in PROFILE.get("经验不符", []):
        if kw in job.title:
            return f"经验不符({kw})"
    return None


def parse_salary_low_k(salary: str) -> float | None:
    """把薪资文本解析为「下限 K/月」。

    支持：15-20K / 8000-14000元 / 1.5-2万 / 20K·14薪 / 面议(None)
    """
    if not salary:
        return None
    s = str(salary).replace(" ", "").replace(",", "")
    if "面议" in s:
        return None

    m = re.search(r"(\d+(?:\.\d+)?)\s*[-~至]\s*(\d+(?:\.\d+)?)\s*(万|千|[kK]|元)?", s)
    if m:
        low = float(m.group(1))
        unit = m.group(3) or ""
    else:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(万|千|[kK]|元)", s)
        if not m:
            return None
        low = float(m.group(1))
        unit = m.group(2) or ""

    if unit == "万":
        return low * 10
    if unit == "千":
        return low
    if unit in ("k", "K"):
        return low
    if unit == "元":
        return low / 1000
    return None


def score_job(job: JobPosting) -> ScoredJob:
    text = _text_of(job)
    upper = text.upper()
    title_low = (job.title or "").lower()
    reasons: list[str] = []

    # ---------- 1. 硬性排除 ----------
    for kw in PROFILE.get("岗位类型不符", []):
        if kw.lower() in title_low:
            return _skip(job, f"非技术岗({kw})")

    # 能力边界外 / 技术栈外（标题匹配，大小写不敏感）
    for kw in PROFILE.get("能力边界外", []) + PROFILE.get("技术栈外", []):
        if kw.lower() in title_low:
            return _skip(job, f"岗位方向不符({kw})")

    for kw in PROFILE.get("学历不符", []):
        if kw in text:
            return _skip(job, f"学历不符({kw})")

    for kw in PROFILE.get("经验不符", []):
        if kw in text:
            return _skip(job, f"经验不符({kw})")

    for kw in PROFILE.get("语言不符", []):
        if kw.lower() in text.lower():
            return _skip(job, f"语言要求不符({kw})")

    # ---------- 2. JD 质量闸门 ----------
    q = PROFILE.get("jd_quality") or {}
    min_chars = int(q.get("min_chars", 40))
    max_chars = int(q.get("max_chars", 6000))
    require_verified = bool(q.get("require_verified", True))

    raw = job.raw if isinstance(job.raw, dict) else {}
    if require_verified and raw.get("jd_verified") is False:
        return _skip(job, f"JD未通过校验({str(raw.get('jd_error',''))[:24]})")

    jd = (job.jd_text or "").strip()
    if len(jd) < min_chars:
        return _skip(job, f"JD缺失或过短({len(jd)}字)")
    if len(jd) > max_chars:
        return _skip(job, f"JD长度异常({len(jd)}字)，疑似抓取污染")

    # ---------- 2.5 薪资下限（0 = 不过滤） ----------
    floor = int(PROFILE.get("salary_floor_k") or 0)
    if floor > 0:
        low_k = parse_salary_low_k(job.salary)
        if low_k is not None and low_k < floor:
            return _skip(job, f"薪资低于下限({job.salary} < {floor}K)")

    # ---------- 3. 正向闸门（必须命中 AI 本体信号） ----------
    signals = PROFILE.get("AI应用信号") or []
    if signals and not has_ai_signal(text, signals):
        return _skip(job, "非AI方向")

    # ---------- 3.5 JD 级技术栈排除（标题看不出来、JD 写明非本人栈） ----------
    for rule in PROFILE.get("jd_stack_exclusions") or []:
        term = str(rule.get("term") or "")
        unless = [str(x) for x in (rule.get("unless") or [])]
        if term and term_hit(term, jd):
            if not any(term_hit(u, jd) for u in unless):
                return _skip(job, f"JD技术栈不符({term})")

    # ---------- 4. 分层加权打分 ----------
    group_hits: dict[str, list[tuple[int, str]]] = {}
    for w, kw, group in _FLAT:
        if kw.lower() in text.lower():
            group_hits.setdefault(group, []).append((w, kw))

    score = 0
    for group, hits in group_hits.items():
        hits.sort(reverse=True)
        top_w, top_kw = hits[0]
        add = top_w
        if len(hits) > 1:
            add += min((len(hits) - 1) * 3, 9)
        score += add
        extra = f"(+{','.join(k for _, k in hits[1:3])})" if len(hits) > 1 else ""
        reasons.append(f"{GROUP_LABEL.get(group, group)}:{top_kw}{extra}")

    # ---------- 5. 经验年限正向加分 ----------
    if re.search(r"(5-10年|10年以上|3-5年)", text):
        score += 8
        reasons.append("经验年限匹配")

    # ---------- 6. 优先级判定 ----------
    th = PROFILE.get("thresholds") or {}
    high_at = int(th.get("high", 55))
    medium_at = int(th.get("medium", 40))
    high_needs_fde = bool(th.get("high_requires_fde_signal", True))

    has_fde_signal = bool(group_hits.get("FDE稀缺能力") or group_hits.get("行业背景"))

    if score >= high_at and (has_fde_signal or not high_needs_fde):
        priority = "HIGH"
    elif score >= medium_at:
        priority = "MEDIUM"
    elif score > 0:
        priority = "LOW"
    else:
        priority = "SKIP"

    if priority == "HIGH" and has_fde_signal:
        reasons.append("✓命中FDE场景/行业优势")

    return ScoredJob(job, score, reasons or ["无明显命中"], priority)


def rank_jobs(jobs: list[JobPosting]) -> list[ScoredJob]:
    scored = [score_job(j) for j in jobs]
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "SKIP": 3}
    return sorted(scored, key=lambda s: (order.get(s.priority, 9), -s.score))


def summarize(scored: list[ScoredJob]) -> str:
    high = [s for s in scored if s.priority == "HIGH"]
    medium = [s for s in scored if s.priority == "MEDIUM"]
    low = [s for s in scored if s.priority == "LOW"]
    skip = [s for s in scored if s.priority == "SKIP"]

    lines = [
        "=" * 66,
        f"岗位筛选结果（方向：{_DEC.direction[:40]}）",
        "=" * 66,
        f"共 {len(scored)} 条 | HIGH {len(high)} | MEDIUM {len(medium)} "
        f"| LOW {len(low)} | SKIP {len(skip)}",
        "",
    ]
    for label, items in (("【重点关注】", high), ("【值得关注】", medium), ("【备选】", low)):
        if not items:
            continue
        lines.append(label)
        for s in items[:15]:
            lines.append(str(s))
        lines.append("")
    if skip:
        lines.append("【已排除】")
        for s in skip[:8]:
            lines.append(f"  SKIP | {s.job.title} | {s.reasons[0]}")
    return "\n".join(lines)
