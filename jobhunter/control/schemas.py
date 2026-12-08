from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ResumeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    direction: str = ""
    draft_text: str = ""
    draft_content: dict[str, Any] = Field(default_factory=dict)


class ResumeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    direction: str | None = None
    draft_text: str | None = None
    draft_content: dict[str, Any] | None = None


class ResumePublish(BaseModel):
    source_file_name: str = ""
    source_path: str = ""


class StrategyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    resume_id: int | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class StrategyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    resume_id: int | None = None
    config: dict[str, Any] | None = None


class AccountCreate(BaseModel):
    platform: Literal["boss", "zhilian", "liepin"]
    display_name: str = Field(min_length=1, max_length=160)


class DeepSeekSettingsUpdate(BaseModel):
    api_key: str = ""
    model: str | None = None
    base_url: str | None = None
    clear_api_key: bool = False


class InterviewSettingsUpdate(BaseModel):
    app_id: str | None = None
    secret_id: str = ""
    secret_key: str = ""
    engine: str | None = None
    hotword_id: str | None = None
    retention_days: int | None = Field(default=None, ge=0, le=30)
    clear_secret_key: bool = False


class BindingCreate(BaseModel):
    resume_version_id: int
    platform_account_id: int


class TaskCreate(BaseModel):
    task_type: Literal["search", "direct"] = "search"
    platform: Literal["boss", "zhilian", "liepin"]
    platform_account_id: int
    resume_version_id: int
    strategy_id: int
    keywords: list[str] = Field(default_factory=list)
    city: str = ""
    max_send: int = Field(default=10, ge=0, le=90)
    max_fetch: int = Field(default=30, ge=1, le=100)
    dry_run: bool = False
    direct_company: str = ""
    direct_title: str = ""
    job_url: str = ""
    idempotency_key: str = ""

    @model_validator(mode="after")
    def validate_direct(self):
        if self.task_type == "direct":
            if self.platform == "zhilian" and not (
                self.direct_company and self.direct_title
            ):
                raise ValueError("智联定向任务需要公司和岗位标题")
            if self.platform == "boss" and not self.job_url:
                raise ValueError("BOSS 定向任务需要岗位 URL")
            if self.platform == "liepin" and not self.job_url:
                raise ValueError("猎聘定向任务需要岗位 URL")
        return self


class OutcomeUpdate(BaseModel):
    status: Literal[
        "unknown",
        "no_response",
        "replied",
        "interview",
        "rejected",
        "offer",
        "withdrawn",
    ]
    note: str = ""


class MatchAssessment(BaseModel):
    semantic_score: int = Field(ge=0, le=100)
    evidence_coverage: float = Field(ge=0, le=1)
    confidence: Literal["high", "medium", "low"]
    matched_evidence: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    blocking_gaps: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    greeting: str = ""
    greeting_evidence: list[str] = Field(default_factory=list)
    reasoning: str = ""


class TaskEventOut(BaseModel):
    id: int
    level: str
    event_type: str
    message: str
    payload: dict[str, Any]
    created_at: datetime

