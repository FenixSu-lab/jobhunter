from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from jobhunter.core.base import JobPosting

from .llm import (
    PROMPT_VERSION,
    LLMError,
    MatchClient,
    greeting_is_valid,
)
from .models import MatchAssessmentRecord, ResumeVersion, Strategy
from .redaction import redact_resume
from .schemas import MatchAssessment


@dataclass
class RuleResult:
    passed: bool
    score: int
    reasons: list[str] = field(default_factory=list)
    skip_reason: str = ""


@dataclass
class MatchResult:
    assessment: MatchAssessment | None
    rule_score: int
    final_score: int
    decision: str
    reason: str
    greeting: str
    llm_error: str = ""


def _list(config: dict, key: str) -> list[str]:
    return [str(item) for item in (config.get(key) or [])]


def _term_hit(term: str, text: str) -> bool:
    if not term:
        return False
    if re.fullmatch(r"[A-Za-z0-9+#.\-]+", term):
        return bool(
            re.search(
                r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])",
                text,
                re.I,
            )
        )
    return term.lower() in text.lower()


def title_reject_reason(job: JobPosting, config: dict) -> str | None:
    title = (job.title or "").lower()
    for key, label in (
        ("non_technical_titles", "非技术岗"),
        ("capability_exclusions", "能力边界外"),
        ("stack_exclusions", "技术栈外"),
        ("entry_level_markers", "校招/实习"),
    ):
        for term in _list(config, key):
            if term.lower() in title:
                return f"{label}({term})"
    return None


def title_relevance(job: JobPosting) -> int:
    title = (job.title or "").lower()
    hints = (
        "fde",
        "ai应用",
        "大模型",
        "agent",
        "智能体",
        "rag",
        "知识库",
        "数字化",
        "企业信息化",
        "系统实施",
        "项目交付",
        "erp",
        "mes",
        "plm",
        "crm",
        "交付",
        "实施",
        "解决方案",
        "应用开发",
    )
    return sum(3 if hint in title else 0 for hint in hints)


def parse_salary_floor_k(salary: str) -> float | None:
    text = (salary or "").replace(" ", "").replace(",", "")
    if not text or "面议" in text:
        return None
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*[-~至]\s*(\d+(?:\.\d+)?)\s*(万|千|[kK]|元)?",
        text,
    )
    if match:
        low = float(match.group(1))
        unit = match.group(3) or ""
    else:
        match = re.search(r"(\d+(?:\.\d+)?)\s*(万|千|[kK]|元)", text)
        if not match:
            return None
        low = float(match.group(1))
        unit = match.group(2)
    if unit == "万":
        return low * 10
    if unit == "元":
        return low / 1000
    return low


def evaluate_rules(job: JobPosting, config: dict) -> RuleResult:
    title = job.title or ""
    text = " ".join(
        [
            title,
            job.company or "",
            job.jd_text or "",
            job.tags and " ".join(job.tags) or "",
            job.degree or "",
            job.experience or "",
        ]
    )
    rejected = title_reject_reason(job, config)
    if rejected:
        return RuleResult(False, 0, skip_reason=rejected)

    jd = (job.jd_text or "").strip()
    quality = config.get("jd_quality") or {}
    min_chars = int(quality.get("min_chars", 40))
    max_chars = int(quality.get("max_chars", 6000))
    if quality.get("require_verified", True) and job.raw.get("jd_verified") is False:
        return RuleResult(
            False,
            0,
            skip_reason=f"JD未通过校验({job.raw.get('jd_error', '')})",
        )
    if len(jd) < min_chars:
        return RuleResult(False, 0, skip_reason=f"JD缺失或过短({len(jd)}字)")
    if len(jd) > max_chars:
        return RuleResult(False, 0, skip_reason=f"JD长度异常({len(jd)}字)")

    for term in _list(config, "education_exclusions"):
        if term in text:
            return RuleResult(False, 0, skip_reason=f"学历要求不符({term})")
    for term in _list(config, "entry_level_markers"):
        if term in text:
            return RuleResult(False, 0, skip_reason=f"校招/实习({term})")
    for term in _list(config, "language_exclusions"):
        if term.lower() in text.lower():
            return RuleResult(False, 0, skip_reason=f"语言要求不符({term})")

    floor = int(config.get("salary_floor_k") or 0)
    low_k = parse_salary_floor_k(job.salary)
    if floor and low_k is not None and low_k < floor:
        return RuleResult(
            False, 0, skip_reason=f"薪资低于下限({job.salary} < {floor}K)"
        )

    signals = _list(config, "ai_signals")
    if signals and not any(_term_hit(signal, text) for signal in signals):
        return RuleResult(False, 0, skip_reason="非AI方向")

    for rule in config.get("jd_stack_exclusions") or []:
        term = str(rule.get("term") or "")
        unless = [str(item) for item in (rule.get("unless") or [])]
        if _term_hit(term, jd) and not any(_term_hit(item, jd) for item in unless):
            return RuleResult(False, 0, skip_reason=f"JD技术栈不符({term})")

    dimensions = config.get("scoring_dimensions") or {}
    reasons: list[str] = []
    score = 0
    for group, specs in dimensions.items():
        hits: list[tuple[int, str]] = []
        for label, spec in (specs or {}).items():
            for keyword in spec.get("keywords") or []:
                if str(keyword).lower() in text.lower():
                    hits.append((int(spec.get("weight", 0)), str(keyword)))
        if not hits:
            continue
        hits.sort(reverse=True)
        add = hits[0][0] + min(9, max(0, len(hits) - 1) * 3)
        score += add
        reasons.append(f"{group}:{hits[0][1]} (+{add})")
    score = min(100, score)
    return RuleResult(True, score, reasons=reasons)


def _job_hash(job: JobPosting) -> str:
    raw = "|".join(
        [
            job.platform,
            job.job_id,
            job.title,
            job.company,
            job.jd_text,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _strategy_hash(config: dict) -> str:
    raw = json.dumps(config, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_evidence(text: str) -> str:
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]", "", (text or "").lower())


def _evidence_grounded(evidence: list[str], resume_text: str) -> bool:
    """Require a meaningful 4-character overlap with the source resume."""
    source = _normalize_evidence(resume_text)
    for item in evidence:
        normalized = _normalize_evidence(item)
        if len(normalized) < 4:
            continue
        windows = [
            normalized[index : index + 4]
            for index in range(0, max(1, len(normalized) - 3))
        ]
        if any(window in source for window in windows):
            return True
    return False


class MatchingService:
    def __init__(self, llm: MatchClient | None):
        self.llm = llm

    def assess(
        self,
        session: Session,
        resume_version: ResumeVersion,
        strategy: Strategy,
        job: JobPosting,
    ) -> MatchResult:
        config = strategy.config or {}
        rules = evaluate_rules(job, config)
        if not rules.passed:
            return MatchResult(
                None,
                rules.score,
                0,
                "skip",
                rules.skip_reason,
                "",
            )

        cache_key = hashlib.sha256(
            (
                _job_hash(job)
                + _strategy_hash(config)
                + str(resume_version.id)
                + PROMPT_VERSION
                + getattr(self.llm, "model_name", "none")
            ).encode("utf-8")
        ).hexdigest()
        cached = session.scalar(
            select(MatchAssessmentRecord).where(
                MatchAssessmentRecord.cache_key == cache_key
            )
        )
        if cached:
            assessment = MatchAssessment.model_validate(cached.assessment_json)
            llm_error = ""
        elif self.llm is None:
            assessment = None
            llm_error = "未配置 AI 客户端"
        else:
            safe_text, safe_content = redact_resume(
                resume_version.text, resume_version.content_json
            )
            try:
                assessment = self.llm.assess(
                    safe_text,
                    safe_content,
                    job.title,
                    "[招聘公司]",
                    job.jd_text,
                    config,
                )
                session.add(
                    MatchAssessmentRecord(
                        cache_key=cache_key,
                        resume_version_id=resume_version.id,
                        job_hash=_job_hash(job),
                        strategy_hash=_strategy_hash(config),
                        model=getattr(self.llm, "model_name", ""),
                        prompt_version=PROMPT_VERSION,
                        assessment_json=assessment.model_dump(),
                    )
                )
                session.commit()
                llm_error = ""
            except LLMError as exc:
                assessment = None
                llm_error = str(exc)

        if assessment is None:
            reason = f"AI评审不可用，转人工审核: {llm_error}"
            return MatchResult(
                None,
                rules.score,
                max(0, round(rules.score * 0.4)),
                "review",
                reason,
                self._fallback_greeting(job, config),
                llm_error,
            )

        final_score = round(0.4 * rules.score + 0.6 * assessment.semantic_score)
        auto_threshold = int(config.get("auto_threshold", 80))
        review_threshold = int(config.get("review_threshold", 70))
        coverage_threshold = float(
            config.get("evidence_coverage_threshold", 0.7)
        )
        evidence_grounded = _evidence_grounded(
            assessment.matched_evidence, resume_version.text
        )
        greeting_grounded = _evidence_grounded(
            assessment.greeting_evidence, resume_version.text
        )
        auto_ready = (
            final_score >= auto_threshold
            and assessment.semantic_score >= auto_threshold
            and assessment.evidence_coverage >= coverage_threshold
            and assessment.confidence == "high"
            and not assessment.blocking_gaps
            and not assessment.contradictions
            and evidence_grounded
            and greeting_grounded
        )
        if auto_ready:
            decision = "auto_apply"
            reason = "；".join(rules.reasons[:4]) or "硬规则与语义匹配均通过"
        elif final_score >= review_threshold:
            decision = "review"
            blockers = assessment.blocking_gaps + assessment.contradictions
            reason = "需要人工确认"
            if blockers:
                reason += "：" + "；".join(blockers[:2])
            elif assessment.evidence_coverage < coverage_threshold:
                reason += "：证据覆盖不足"
            elif assessment.confidence != "high":
                reason += "：匹配置信度不足"
            elif not evidence_grounded or not greeting_grounded:
                reason += "：AI证据未能在简历原文中核实"
        else:
            decision = "skip"
            reason = f"综合匹配度不足({final_score})"

        greeting = assessment.greeting.strip()
        max_chars = int(config.get("greeting_max_chars", 100))
        if not greeting_is_valid(greeting, max_chars):
            greeting = self._fallback_greeting(job, config)
        return MatchResult(
            assessment,
            rules.score,
            final_score,
            decision,
            reason,
            greeting,
        )

    @staticmethod
    def _fallback_greeting(job: JobPosting, config: dict) -> str:
        bank = config.get("experience_bank") or {}
        lines: list[str] = []
        for values in bank.values():
            if isinstance(values, list):
                lines.extend(str(item) for item in values if item)
        evidence = lines[0] if lines else "相关项目我实际做过，可以具体聊实施过程。"
        closing = (config.get("closing_lines") or {}).get(
            "medium", "有兴趣可以细聊下"
        )
        opener = f"看了 JD 里{job.title[:18]}这个方向，"
        max_chars = int(config.get("greeting_max_chars", 100))
        message = f"{opener}{evidence}{closing}"
        if len(message) <= max_chars:
            return message
        budget = max(20, max_chars - len(opener) - len(closing))
        return f"{opener}{evidence[:budget].rstrip('，。；; ')}{closing}"

