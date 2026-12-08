from __future__ import annotations

import json
import time
from typing import Protocol

import httpx

from .settings import get_setting
from .schemas import MatchAssessment

PROMPT_VERSION = "v1"
BANNED_GREETING_PHRASES = (
    "本人具有",
    "期待与贵司",
    "希望贵司",
    "熟练掌握各项技能",
    "我做过类似的项目",
    "期待您的回复",
)


class LLMError(RuntimeError):
    pass


class MatchClient(Protocol):
    model_name: str

    def assess(
        self,
        safe_resume_text: str,
        safe_resume_content: dict,
        job_title: str,
        company: str,
        jd_text: str,
        strategy: dict,
    ) -> MatchAssessment: ...


def build_match_prompt(
    safe_resume_text: str,
    safe_resume_content: dict,
    job_title: str,
    company: str,
    jd_text: str,
    strategy: dict,
) -> list[dict[str, str]]:
    safe_structured = {
        key: value
        for key, value in safe_resume_content.items()
        if key not in {"raw_text", "redaction_aliases", "_stored_file"}
    }
    resume_packet = {
        "text": safe_resume_text[:7000],
        "structured": safe_structured,
    }
    job_packet = {
        "title": job_title,
        "company_alias": company,
        "jd": jd_text[:7000],
        "expected_positions": strategy.get("expected_positions", []),
        "direction": strategy.get("direction", ""),
        "hard_capability_exclusions": strategy.get("capability_exclusions", []),
    }
    schema = {
        "semantic_score": "0-100 integer",
        "evidence_coverage": "0-1 number",
        "confidence": "high|medium|low",
        "matched_evidence": ["resume facts that directly match explicit JD requirements"],
        "gaps": ["requirements not demonstrated by the resume"],
        "blocking_gaps": ["must-have gaps that make auto-apply unsafe"],
        "contradictions": ["explicit conflicts between resume and JD"],
        "greeting": "Chinese greeting, 60-100 chars, grounded only in supplied evidence",
        "greeting_evidence": ["resume facts used in the greeting"],
        "reasoning": "short Chinese justification",
    }
    system = (
        "你是严谨的求职简历与 JD 匹配评审器。只使用输入中明确存在的事实，"
        "不得猜测或补写经历。先判断岗位核心要求，再找出简历中的直接证据。"
        "如果没有证据，必须写入 gaps；若岗位要求超出客观能力边界，写入 "
        "blocking_gaps。输出严格 JSON，不要 Markdown。招呼语必须口语化、引用 JD "
        "中的具体方向，并使用真实简历数字；禁止空泛推销和虚构公司名。"
    )
    user = (
        "请按以下 JSON 字段输出：\n"
        + json.dumps(schema, ensure_ascii=False)
        + "\n\n简历：\n"
        + json.dumps(resume_packet, ensure_ascii=False)
        + "\n\n岗位：\n"
        + json.dumps(job_packet, ensure_ascii=False)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


class DeepSeekClient:
    """DeepSeek's fixed chat-completions endpoint with strict JSON output."""

    model_name: str

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 2,
    ):
        self.api_key = api_key or get_setting("DEEPSEEK_API_KEY")
        self.model_name = model or get_setting("DEEPSEEK_MODEL", "deepseek-chat")
        self.base_url = (
            base_url
            or get_setting("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        ).rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries

    def assess(
        self,
        safe_resume_text: str,
        safe_resume_content: dict,
        job_title: str,
        company: str,
        jd_text: str,
        strategy: dict,
    ) -> MatchAssessment:
        if not self.api_key:
            raise LLMError("未配置 DEEPSEEK_API_KEY")
        messages = build_match_prompt(
            safe_resume_text,
            safe_resume_content,
            job_title,
            company,
            jd_text,
            strategy,
        )
        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(
                        f"{self.base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                    response.raise_for_status()
                body = response.json()
                content = body["choices"][0]["message"]["content"]
                parsed = _parse_json_object(content)
                return MatchAssessment.model_validate(parsed)
            except Exception as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))
        raise LLMError(f"DeepSeek 调用失败: {last_error}") from last_error


def _parse_json_object(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("LLM 未返回 JSON 对象")
    return json.loads(text[start : end + 1])


def greeting_is_valid(message: str, max_chars: int = 100) -> bool:
    text = (message or "").strip()
    if not text or len(text) > max_chars:
        return False
    if any(phrase in text for phrase in BANNED_GREETING_PHRASES):
        return False
    return any(char.isdigit() for char in text)

