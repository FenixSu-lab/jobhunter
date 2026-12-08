from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Resume(Base):
    __tablename__ = "jh_resumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    direction: Mapped[str] = mapped_column(String(300), default="")
    draft_text: Mapped[str] = mapped_column(Text, default="")
    draft_content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class ResumeVersion(Base):
    __tablename__ = "jh_resume_versions"
    __table_args__ = (
        UniqueConstraint("resume_id", "version_no", name="uk_resume_version"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resume_id: Mapped[int] = mapped_column(
        ForeignKey("jh_resumes.id"), nullable=False, index=True
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    content_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source_file_name: Mapped[str] = mapped_column(String(255), default="")
    source_path: Mapped[str] = mapped_column(String(1024), default="")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Strategy(Base):
    __tablename__ = "jh_strategies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    resume_id: Mapped[int | None] = mapped_column(
        ForeignKey("jh_resumes.id"), nullable=True, index=True
    )
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow
    )


class PlatformAccount(Base):
    __tablename__ = "jh_platform_accounts"
    __table_args__ = (
        UniqueConstraint("platform", "display_name", name="uk_platform_account"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    profile_dir: Mapped[str] = mapped_column(String(1024), nullable=False)
    login_status: Mapped[str] = mapped_column(String(32), default="unknown")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ResumeAccountBinding(Base):
    __tablename__ = "jh_resume_account_bindings"
    __table_args__ = (
        UniqueConstraint(
            "resume_version_id",
            "platform_account_id",
            name="uk_resume_version_account",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resume_version_id: Mapped[int] = mapped_column(
        ForeignKey("jh_resume_versions.id"), nullable=False, index=True
    )
    platform_account_id: Mapped[int] = mapped_column(
        ForeignKey("jh_platform_accounts.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Task(Base):
    __tablename__ = "jh_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    platform_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("jh_platform_accounts.id"), nullable=True, index=True
    )
    resume_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("jh_resume_versions.id"), nullable=True, index=True
    )
    strategy_id: Mapped[int | None] = mapped_column(
        ForeignKey("jh_strategies.id"), nullable=True
    )
    strategy_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    stats_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str] = mapped_column(Text, default="")
    idempotency_key: Mapped[str] = mapped_column(String(128), default="", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TaskEvent(Base):
    __tablename__ = "jh_task_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        ForeignKey("jh_tasks.id"), nullable=False, index=True
    )
    level: Mapped[str] = mapped_column(String(16), default="info")
    event_type: Mapped[str] = mapped_column(String(64), default="progress")
    message: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TaskCandidate(Base):
    __tablename__ = "jh_task_candidates"
    __table_args__ = (
        UniqueConstraint("task_id", "job_key", name="uk_task_job"),
        Index("idx_candidate_decision", "decision"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        ForeignKey("jh_tasks.id"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    job_key: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    company: Mapped[str] = mapped_column(String(255), default="")
    salary: Mapped[str] = mapped_column(String(96), default="")
    city: Mapped[str] = mapped_column(String(96), default="")
    url: Mapped[str] = mapped_column(String(1024), default="")
    jd_text: Mapped[str] = mapped_column(Text, default="")
    jd_raw: Mapped[str] = mapped_column(Text, default="")
    jd_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    rule_score: Mapped[int] = mapped_column(Integer, default=0)
    semantic_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_score: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[str] = mapped_column(String(16), default="")
    evidence_coverage: Mapped[float] = mapped_column(default=0.0)
    decision: Mapped[str] = mapped_column(String(24), default="review")
    decision_reason: Mapped[str] = mapped_column(Text, default="")
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    gaps_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    greeting: Mapped[str] = mapped_column(Text, default="")
    approval_status: Mapped[str] = mapped_column(String(24), default="pending")
    application_status: Mapped[str] = mapped_column(String(32), default="not_sent")
    application_detail: Mapped[str] = mapped_column(Text, default="")
    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MatchAssessmentRecord(Base):
    __tablename__ = "jh_match_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cache_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    resume_version_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    job_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), default="")
    prompt_version: Mapped[str] = mapped_column(String(32), default="v1")
    assessment_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ApplicationRecord(Base):
    """Extension of the existing jh_applications table.

    Legacy columns are kept so historical records and external SQL reports remain
    readable. New fields are nullable for backward compatibility.
    """

    __tablename__ = "jh_applications"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    job_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    job_key: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    company: Mapped[str] = mapped_column(String(255), default="")
    score: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[str] = mapped_column(String(16), default="")
    greeting: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="sent")
    detail: Mapped[str] = mapped_column(Text, default="")
    applied_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    task_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    candidate_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True
    )
    resume_version_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True
    )
    platform_account_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True
    )
    outcome_status: Mapped[str] = mapped_column(String(32), default="unknown")
    outcome_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )


class ApplicationOutcomeEvent(Base):
    __tablename__ = "jh_application_outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("jh_applications.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

