from __future__ import annotations

import re
from typing import Any

PHONE_RE = re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
URL_RE = re.compile(r"https?://[^\s，。；;]+", re.I)
COMPANY_RE = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9（）()·\- ]{2,32}"
    r"(?:股份有限公司|有限责任公司|有限公司|集团有限公司|集团|公司)"
)
PERSONAL_LABEL_RE = re.compile(
    r"(?im)^\s*(姓名|手机号?|电话|邮箱|身份证号?|住址|地址)\s*[:：].*$"
)


def redact_text(text: str) -> tuple[str, dict[str, str]]:
    """Remove direct identifiers and replace employer names with stable aliases."""
    aliases: dict[str, str] = {}
    cleaned = PERSONAL_LABEL_RE.sub("", text or "")
    cleaned = PHONE_RE.sub("[PHONE]", cleaned)
    cleaned = EMAIL_RE.sub("[EMAIL]", cleaned)
    cleaned = URL_RE.sub("[URL]", cleaned)

    def replace_company(match: re.Match[str]) -> str:
        name = match.group(0).strip()
        if name in {"公司", "该公司", "贵公司", "前公司", "客户公司"}:
            return name
        if name not in aliases:
            aliases[name] = f"[前雇主{chr(65 + len(aliases))}]"
        return aliases[name]

    cleaned = COMPANY_RE.sub(replace_company, cleaned)
    cleaned = re.sub(r"[ \t\u3000]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip(), aliases


def redact_resume(
    text: str, content: dict[str, Any] | None = None
) -> tuple[str, dict[str, Any]]:
    safe_text, aliases = redact_text(text)
    safe_content = _redact_value(content or {}, aliases)
    return safe_text, safe_content


def _redact_value(value: Any, aliases: dict[str, str]) -> Any:
    if isinstance(value, str):
        safe, discovered = redact_text(value)
        for original, alias in discovered.items():
            aliases.setdefault(original, alias)
        return safe
    if isinstance(value, list):
        return [_redact_value(item, aliases) for item in value]
    if isinstance(value, dict):
        return {str(k): _redact_value(v, aliases) for k, v in value.items()}
    return value

