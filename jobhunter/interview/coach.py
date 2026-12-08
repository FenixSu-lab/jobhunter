from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from jobhunter.control.settings import get_setting
from jobhunter.control.redaction import redact_text

from .store import recent_interviewer_text


class InterviewCoachError(RuntimeError):
    pass


def _messages(
    session: dict[str, Any],
    transcript: str,
    question: str = "",
) -> list[dict[str, str]]:
    system = (
        "你是中文技术面试辅助器。只使用求职者简历和当前对话中存在的事实，"
        "不得虚构经历、数字、公司或项目。问题可能是中文夹杂英文技术词。"
        "输出必须是严格 JSON，不要 Markdown。答案应能直接口述，控制在约30秒，"
        "先给结论和最强证据，再说明难点与处理方式；没有证据的内容放进 gaps。"
    )
    schema = {
        "is_question": "boolean",
        "question": "完整问题",
        "question_type": "project|technical|behavioral|system_design|reverse_question|other",
        "confidence": "0-1 number",
        "answer_30s": "可直接口述的中文回答，约120-220字",
        "evidence": ["来自简历的3条直接证据"],
        "gaps": ["简历未证明但问题需要的点"],
        "followups": ["面试官可能继续追问的2个问题"],
    }
    safe_jd, _ = redact_text((session.get("jd_text") or "")[:5000])
    safe_resume, _ = redact_text((session.get("resume_text") or "")[:6500])
    safe_transcript, _ = redact_text((transcript or "")[-6500:])
    safe_question, _ = redact_text(question or "")
    user = {
        "output_schema": schema,
        "job": {
            "title": session.get("job_title", ""),
            "company_alias": "[COMPANY]",
            "jd": safe_jd,
        },
        "resume": safe_resume,
        "recent_interviewer_transcript": safe_transcript,
        "latest_interviewer_utterance": safe_question,
    }
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise InterviewCoachError("模型未返回 JSON 对象")
    return json.loads(cleaned[start : end + 1])


class InterviewCoach:
    def __init__(self) -> None:
        self.api_key = get_setting("DEEPSEEK_API_KEY")
        self.model = get_setting("DEEPSEEK_MODEL", "deepseek-chat")
        self.base_url = get_setting(
            "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
        ).rstrip("/")

    def _request(self, messages: list[dict[str, str]]) -> tuple[dict[str, Any], int]:
        if not self.api_key:
            raise InterviewCoachError("未配置 DEEPSEEK_API_KEY")
        started = time.perf_counter()
        with httpx.Client(timeout=45) as client:
            response = client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.15,
                    "response_format": {"type": "json_object"},
                },
            )
            response.raise_for_status()
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
        latency_ms = int((time.perf_counter() - started) * 1000)
        return _parse_json(content), latency_ms

    def assess_question(
        self,
        session: dict[str, Any],
        question: str,
    ) -> tuple[dict[str, Any], int]:
        context = recent_interviewer_text(session["id"])
        return self._request(_messages(session, context, question))

    def chat(self, session: dict[str, Any], message: str) -> tuple[dict[str, Any], int]:
        context = recent_interviewer_text(session["id"])
        chat_messages = session.get("chat_messages") or []
        history = [
            {"role": item["role"], "content": item["content"]}
            for item in chat_messages[-8:]
            if item.get("role") in {"user", "assistant"}
        ]
        messages = _messages(session, context, "")
        messages[0] = {
            "role": "system",
            "content": (
                "你是中文技术面试助手。回答用户临时提出的问题，结合当前简历、"
                "岗位和最近期面试对话，不得虚构经历。输出严格 JSON，"
                "字段为 answer_30s、evidence、gaps、followups。"
            ),
        }
        messages.extend(history)
        safe_message, _ = redact_text(message)
        messages.append(
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "request": safe_message,
                        "required_schema": {
                            "answer_30s": "可直接口述的中文回答",
                            "evidence": ["简历证据"],
                            "gaps": ["未证明点"],
                            "followups": ["建议继续追问"],
                        },
                    },
                    ensure_ascii=False,
                ),
            }
        )
        result, latency = self._request(messages)
        if not result.get("answer_30s"):
            raise InterviewCoachError("模型未生成 answer_30s")
        return result, latency


def normalized_question(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
