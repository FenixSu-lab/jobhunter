from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .control.database import BASE_DIR, get_data_dir, get_session_factory
from .control.migrate import initialize_storage
from .control.models import (
    ApplicationOutcomeEvent,
    ApplicationRecord,
    PlatformAccount,
    Resume,
    ResumeAccountBinding,
    ResumeVersion,
    Strategy,
    Task,
    TaskCandidate,
    TaskEvent,
    utcnow,
)
from .control.resume_parser import (
    SUPPORTED_SUFFIXES,
    build_structured_content,
    extract_resume_text,
)
from .control.schemas import (
    AccountCreate,
    BindingCreate,
    DeepSeekSettingsUpdate,
    InterviewSettingsUpdate,
    OutcomeUpdate,
    ResumeCreate,
    ResumePublish,
    ResumeUpdate,
    StrategyCreate,
    StrategyUpdate,
    TaskCreate,
)
from .control.seed import build_seed_strategy
from .control.settings import (
    deepseek_status,
    interview_status,
    update_deepseek,
    update_interview,
)
from .interview import router as interview_router
from .interview import store as interview_store


def _database_session():
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


SessionDep = Annotated[Session, Depends(_database_session)]


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.environ.get("JOBHUNTER_AUTO_INIT", "1") != "0":
        initialize_storage(seed=True)
    interview_store.initialize()
    interview_store.cleanup_expired()
    async def retention_loop():
        while True:
            await asyncio.sleep(3600)
            interview_store.cleanup_expired()

    retention_task = asyncio.create_task(retention_loop())
    try:
        yield
    finally:
        retention_task.cancel()


app = FastAPI(title="JobHunter Workbench", version="0.2.0", lifespan=lifespan)
app.include_router(interview_router)
_manual_account_processes: dict[int, subprocess.Popen] = {}


def _iso(value):
    return value.isoformat() if value is not None else None


def _resume_dict(resume: Resume, versions: list[ResumeVersion] | None = None):
    data = {
        "id": resume.id,
        "name": resume.name,
        "direction": resume.direction,
        "draft_text": resume.draft_text,
        "draft_content": resume.draft_content,
        "archived": resume.archived,
        "created_at": _iso(resume.created_at),
        "updated_at": _iso(resume.updated_at),
    }
    if versions is not None:
        data["versions"] = [_version_dict(item) for item in versions]
    return data


def _version_dict(version: ResumeVersion):
    return {
        "id": version.id,
        "resume_id": version.resume_id,
        "version_no": version.version_no,
        "text": version.text,
        "content_json": version.content_json,
        "source_file_name": version.source_file_name,
        "source_path": version.source_path,
        "content_hash": version.content_hash,
        "created_at": _iso(version.created_at),
    }


def _strategy_dict(strategy: Strategy):
    return {
        "id": strategy.id,
        "name": strategy.name,
        "resume_id": strategy.resume_id,
        "config": strategy.config,
        "created_at": _iso(strategy.created_at),
        "updated_at": _iso(strategy.updated_at),
    }


def _account_dict(account: PlatformAccount):
    return {
        "id": account.id,
        "platform": account.platform,
        "display_name": account.display_name,
        "profile_dir": account.profile_dir,
        "login_status": account.login_status,
        "last_checked_at": _iso(account.last_checked_at),
        "enabled": account.enabled,
        "created_at": _iso(account.created_at),
    }


def _task_dict(task: Task):
    return {
        "id": task.id,
        "task_type": task.task_type,
        "status": task.status,
        "platform": task.platform,
        "platform_account_id": task.platform_account_id,
        "resume_version_id": task.resume_version_id,
        "strategy_id": task.strategy_id,
        "input": task.input_json,
        "stats": task.stats_json,
        "progress": task.progress,
        "total": task.total,
        "cancel_requested": task.cancel_requested,
        "error": task.error,
        "created_at": _iso(task.created_at),
        "started_at": _iso(task.started_at),
        "finished_at": _iso(task.finished_at),
    }


def _candidate_dict(candidate: TaskCandidate):
    return {
        "id": candidate.id,
        "task_id": candidate.task_id,
        "platform": candidate.platform,
        "job_key": candidate.job_key,
        "title": candidate.title,
        "company": candidate.company,
        "salary": candidate.salary,
        "city": candidate.city,
        "url": candidate.url,
        "jd_text": candidate.jd_text,
        "jd_raw": candidate.jd_raw,
        "jd_verified": candidate.jd_verified,
        "rule_score": candidate.rule_score,
        "semantic_score": candidate.semantic_score,
        "final_score": candidate.final_score,
        "confidence": candidate.confidence,
        "evidence_coverage": candidate.evidence_coverage,
        "decision": candidate.decision,
        "decision_reason": candidate.decision_reason,
        "evidence": candidate.evidence_json,
        "gaps": candidate.gaps_json,
        "greeting": candidate.greeting,
        "approval_status": candidate.approval_status,
        "application_status": candidate.application_status,
        "application_detail": candidate.application_detail,
        "created_at": _iso(candidate.created_at),
    }


def _event_dict(event: TaskEvent):
    return {
        "id": event.id,
        "level": event.level,
        "event_type": event.event_type,
        "message": event.message,
        "payload": event.payload,
        "created_at": _iso(event.created_at),
    }


def _application_dict(record: ApplicationRecord):
    return {
        "id": record.id,
        "platform": record.platform,
        "job_key": record.job_key,
        "title": record.title,
        "company": record.company,
        "score": record.score,
        "priority": record.priority,
        "greeting": record.greeting,
        "status": record.status,
        "detail": record.detail,
        "applied_at": _iso(record.applied_at),
        "task_id": record.task_id,
        "candidate_id": record.candidate_id,
        "resume_version_id": record.resume_version_id,
        "platform_account_id": record.platform_account_id,
        "outcome_status": record.outcome_status or "unknown",
        "outcome_updated_at": _iso(record.outcome_updated_at),
    }


@app.get("/api/health")
def health():
    return {"ok": True, "service": "jobhunter-workbench"}


@app.get("/api/settings")
def get_settings():
    return {"deepseek": deepseek_status(), "interview": interview_status()}


@app.put("/api/settings/deepseek")
def save_deepseek_settings(payload: DeepSeekSettingsUpdate):
    return {"deepseek": update_deepseek(**payload.model_dump())}


@app.put("/api/settings/interview")
def save_interview_settings(payload: InterviewSettingsUpdate):
    return {"interview": update_interview(**payload.model_dump())}


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/api/resumes")
def list_resumes(session: SessionDep):
    resumes = session.scalars(
        select(Resume).where(Resume.archived.is_(False)).order_by(Resume.updated_at.desc())
    ).all()
    output = []
    for resume in resumes:
        versions = session.scalars(
            select(ResumeVersion)
            .where(ResumeVersion.resume_id == resume.id)
            .order_by(ResumeVersion.version_no.desc())
        ).all()
        output.append(_resume_dict(resume, versions))
    return output


@app.post("/api/resumes", status_code=201)
def create_resume(payload: ResumeCreate, session: SessionDep):
    resume = Resume(**payload.model_dump())
    session.add(resume)
    session.flush()
    _, _, base_config, _ = build_seed_strategy()
    base_config["direction"] = payload.direction
    session.add(
        Strategy(
            name=f"{payload.name} 默认策略",
            resume_id=resume.id,
            config=base_config,
        )
    )
    session.commit()
    session.refresh(resume)
    return _resume_dict(resume, [])


@app.get("/api/resumes/{resume_id}")
def get_resume(resume_id: int, session: SessionDep):
    resume = session.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "简历不存在")
    versions = session.scalars(
        select(ResumeVersion)
        .where(ResumeVersion.resume_id == resume.id)
        .order_by(ResumeVersion.version_no.desc())
    ).all()
    return _resume_dict(resume, versions)


@app.patch("/api/resumes/{resume_id}")
def update_resume(resume_id: int, payload: ResumeUpdate, session: SessionDep):
    resume = session.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "简历不存在")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(resume, key, value)
    resume.updated_at = utcnow()
    session.commit()
    return get_resume(resume_id, session)


@app.post("/api/resumes/{resume_id}/upload")
async def upload_resume(
    resume_id: int,
    session: SessionDep,
    file: UploadFile = File(...),
):
    resume = session.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "简历不存在")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise HTTPException(400, "仅支持 PDF、DOCX、TXT、MD")
    payload = await file.read()
    if len(payload) > 20 * 1024 * 1024:
        raise HTTPException(400, "文件不能超过 20MB")
    try:
        text = extract_resume_text(file.filename or f"resume{suffix}", payload)
    except Exception as exc:
        raise HTTPException(400, f"简历解析失败: {exc}") from exc
    if not text.strip():
        raise HTTPException(400, "没有从文件中提取到文本")
    target_dir = get_data_dir() / "resumes" / str(resume_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{suffix}"
    target = target_dir / stored_name
    target.write_bytes(payload)
    resume.draft_text = text
    resume.draft_content = build_structured_content(
        text, filename=file.filename or stored_name
    )
    resume.draft_content["_stored_file"] = str(target)
    resume.updated_at = utcnow()
    session.commit()
    return {
        "resume": _resume_dict(resume, []),
        "extracted": resume.draft_content,
        "source_path": str(target),
    }


@app.post("/api/resumes/{resume_id}/publish", status_code=201)
def publish_resume(
    resume_id: int, payload: ResumePublish, session: SessionDep
):
    resume = session.get(Resume, resume_id)
    if not resume:
        raise HTTPException(404, "简历不存在")
    if not resume.draft_text.strip():
        raise HTTPException(400, "简历正文为空，不能发布")
    latest = session.scalar(
        select(func.max(ResumeVersion.version_no)).where(
            ResumeVersion.resume_id == resume_id
        )
    )
    source_path = payload.source_path or resume.draft_content.get(
        "_stored_file", ""
    )
    source_name = payload.source_file_name or (
        Path(source_path).name if source_path else ""
    )
    version = ResumeVersion(
        resume_id=resume_id,
        version_no=int(latest or 0) + 1,
        text=resume.draft_text,
        content_json=resume.draft_content,
        source_file_name=source_name,
        source_path=source_path,
        content_hash=hashlib.sha256(resume.draft_text.encode("utf-8")).hexdigest(),
    )
    session.add(version)
    session.commit()
    session.refresh(version)
    return _version_dict(version)


@app.get("/api/resume-versions")
def list_resume_versions(session: SessionDep, resume_id: int | None = None):
    query = select(ResumeVersion).order_by(ResumeVersion.created_at.desc())
    if resume_id:
        query = query.where(ResumeVersion.resume_id == resume_id)
    return [_version_dict(item) for item in session.scalars(query).all()]


@app.get("/api/strategies")
def list_strategies(session: SessionDep):
    items = session.scalars(select(Strategy).order_by(Strategy.updated_at.desc())).all()
    return [_strategy_dict(item) for item in items]


@app.post("/api/strategies", status_code=201)
def create_strategy(payload: StrategyCreate, session: SessionDep):
    strategy = Strategy(**payload.model_dump())
    session.add(strategy)
    session.commit()
    session.refresh(strategy)
    return _strategy_dict(strategy)


@app.patch("/api/strategies/{strategy_id}")
def update_strategy(
    strategy_id: int, payload: StrategyUpdate, session: SessionDep
):
    strategy = session.get(Strategy, strategy_id)
    if not strategy:
        raise HTTPException(404, "策略不存在")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(strategy, key, value)
    strategy.updated_at = utcnow()
    session.commit()
    return _strategy_dict(strategy)


@app.get("/api/accounts")
def list_accounts(session: SessionDep):
    accounts = session.scalars(
        select(PlatformAccount).order_by(PlatformAccount.created_at)
    ).all()
    return [_account_dict(item) for item in accounts]


@app.post("/api/accounts", status_code=201)
def create_account(payload: AccountCreate, session: SessionDep):
    existing = session.scalar(
        select(PlatformAccount).where(
            PlatformAccount.platform == payload.platform,
            PlatformAccount.display_name == payload.display_name,
        )
    )
    if existing:
        raise HTTPException(409, "同平台账号名称已存在")
    safe_name = hashlib.sha256(
        f"{payload.platform}:{payload.display_name}".encode("utf-8")
    ).hexdigest()[:12]
    profile_dir = get_data_dir() / "profiles" / payload.platform / safe_name
    profile_dir.mkdir(parents=True, exist_ok=True)
    account = PlatformAccount(
        platform=payload.platform,
        display_name=payload.display_name,
        profile_dir=str(profile_dir),
    )
    session.add(account)
    session.commit()
    session.refresh(account)
    return _account_dict(account)


@app.post("/api/accounts/{account_id}/login", status_code=202)
def start_account_login(account_id: int, session: SessionDep):
    account = session.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(404, "平台账号不存在")
    process = _manual_account_processes.get(account_id)
    if process is not None and process.poll() is None:
        raise HTTPException(409, "账号页面正在人工使用，请先关闭该浏览器")
    active = session.scalar(
        select(Task).where(
            Task.platform_account_id == account_id,
            Task.task_type == "login",
            Task.status.in_(["queued", "running"]),
        )
    )
    if active:
        return _task_dict(active)
    task = Task(
        task_type="login",
        platform=account.platform,
        platform_account_id=account.id,
        input_json={"max_wait": 600},
    )
    session.add(task)
    session.commit()
    session.refresh(task)
    return _task_dict(task)


@app.post("/api/accounts/{account_id}/open", status_code=202)
def open_account_page(account_id: int, session: SessionDep):
    account = session.get(PlatformAccount, account_id)
    if not account:
        raise HTTPException(404, "平台账号不存在")
    active = session.scalar(
        select(Task).where(
            Task.platform_account_id == account_id,
            Task.status.in_(["queued", "running"]),
        )
    )
    if active:
        raise HTTPException(409, "该账号仍有任务运行，请先等待或取消任务")

    process = _manual_account_processes.get(account_id)
    if process is not None and process.poll() is None:
        return {"ok": True, "pid": process.pid, "message": "账号页面已打开"}

    log_dir = get_data_dir() / "runlogs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stdout = (log_dir / f"account-{account_id}.stdout.log").open("w", encoding="utf-8")
    stderr = (log_dir / f"account-{account_id}.stderr.log").open("w", encoding="utf-8")
    creationflags = 0
    if os.name == "nt":
        creationflags = (
            subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    try:
        process = subprocess.Popen(
            [
                sys.executable,
                "-u",
                "-B",
                "-m",
                "jobhunter.open_account",
                account.platform,
                account.profile_dir,
            ],
            cwd=str(BASE_DIR),
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            creationflags=creationflags,
        )
    finally:
        stdout.close()
        stderr.close()
    _manual_account_processes[account_id] = process
    return {
        "ok": True,
        "pid": process.pid,
        "message": "正在打开已登录账号页面",
    }


@app.get("/api/bindings")
def list_bindings(session: SessionDep):
    items = session.scalars(
        select(ResumeAccountBinding).order_by(ResumeAccountBinding.created_at.desc())
    ).all()
    return [
        {
            "id": item.id,
            "resume_version_id": item.resume_version_id,
            "platform_account_id": item.platform_account_id,
            "created_at": _iso(item.created_at),
        }
        for item in items
    ]


@app.post("/api/bindings", status_code=201)
def bind_resume_account(payload: BindingCreate, session: SessionDep):
    version = session.get(ResumeVersion, payload.resume_version_id)
    account = session.get(PlatformAccount, payload.platform_account_id)
    if not version or not account:
        raise HTTPException(404, "简历版本或平台账号不存在")
    existing = session.scalar(
        select(ResumeAccountBinding).where(
            ResumeAccountBinding.resume_version_id == version.id,
            ResumeAccountBinding.platform_account_id == account.id,
        )
    )
    if existing:
        return {
            "id": existing.id,
            "resume_version_id": existing.resume_version_id,
            "platform_account_id": existing.platform_account_id,
            "created_at": _iso(existing.created_at),
        }
    binding = ResumeAccountBinding(
        resume_version_id=version.id, platform_account_id=account.id
    )
    session.add(binding)
    session.commit()
    session.refresh(binding)
    return {
        "id": binding.id,
        "resume_version_id": binding.resume_version_id,
        "platform_account_id": binding.platform_account_id,
        "created_at": _iso(binding.created_at),
    }


@app.delete("/api/bindings/{binding_id}", status_code=204)
def delete_binding(binding_id: int, session: SessionDep):
    binding = session.get(ResumeAccountBinding, binding_id)
    if not binding:
        raise HTTPException(404, "绑定不存在")
    session.delete(binding)
    session.commit()


@app.get("/api/tasks")
def list_tasks(
    session: SessionDep,
    limit: int = Query(default=50, ge=1, le=200),
):
    tasks = session.scalars(
        select(Task).order_by(Task.created_at.desc()).limit(limit)
    ).all()
    return [_task_dict(item) for item in tasks]


@app.get("/api/tasks/{task_id}")
def get_task(task_id: int, session: SessionDep):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    candidates = session.scalars(
        select(TaskCandidate)
        .where(TaskCandidate.task_id == task_id)
        .order_by(TaskCandidate.final_score.desc(), TaskCandidate.id)
    ).all()
    events = session.scalars(
        select(TaskEvent)
        .where(TaskEvent.task_id == task_id)
        .order_by(TaskEvent.created_at.desc())
        .limit(100)
    ).all()
    data = _task_dict(task)
    data["strategy_snapshot"] = task.strategy_snapshot
    data["candidates"] = [_candidate_dict(item) for item in candidates]
    data["events"] = [_event_dict(item) for item in events]
    return data


@app.post("/api/tasks", status_code=201)
def create_task(payload: TaskCreate, session: SessionDep):
    process = _manual_account_processes.get(payload.platform_account_id)
    if process is not None and process.poll() is None:
        raise HTTPException(409, "该账号页面正在人工使用，请先关闭浏览器再启动任务")
    if payload.idempotency_key:
        existing = session.scalar(
            select(Task).where(Task.idempotency_key == payload.idempotency_key)
        )
        if existing:
            return _task_dict(existing)
    account = session.get(PlatformAccount, payload.platform_account_id)
    version = session.get(ResumeVersion, payload.resume_version_id)
    strategy = session.get(Strategy, payload.strategy_id)
    if not account or not version or not strategy:
        raise HTTPException(404, "账号、简历版本或策略不存在")
    if account.platform != payload.platform:
        raise HTTPException(400, "任务平台与账号平台不一致")
    if strategy.resume_id and strategy.resume_id != version.resume_id:
        raise HTTPException(400, "策略属于另一份简历，请复制或修改策略后再创建任务")
    binding = session.scalar(
        select(ResumeAccountBinding).where(
            ResumeAccountBinding.resume_version_id == version.id,
            ResumeAccountBinding.platform_account_id == account.id,
        )
    )
    if not binding:
        raise HTTPException(400, "该简历版本尚未绑定此平台账号")
    input_json = {
        "keywords": payload.keywords,
        "city": payload.city,
        "max_send": payload.max_send,
        "max_fetch": payload.max_fetch,
        "dry_run": payload.dry_run,
        "direct_company": payload.direct_company,
        "direct_title": payload.direct_title,
        "job_url": payload.job_url,
    }
    task = Task(
        task_type=payload.task_type,
        platform=payload.platform,
        platform_account_id=account.id,
        resume_version_id=version.id,
        strategy_id=strategy.id,
        strategy_snapshot=strategy.config,
        input_json=input_json,
        idempotency_key=payload.idempotency_key,
    )
    session.add(task)
    session.commit()
    session.refresh(task)
    return _task_dict(task)


@app.post("/api/tasks/{task_id}/cancel")
def cancel_task(task_id: int, session: SessionDep):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.status in {"queued", "running"}:
        task.cancel_requested = True
        if task.status == "queued":
            task.status = "cancelled"
            task.finished_at = utcnow()
        session.commit()
    return _task_dict(task)


@app.post("/api/tasks/{task_id}/repeat", status_code=201)
def repeat_task(task_id: int, session: SessionDep):
    original = session.get(Task, task_id)
    if not original or original.task_type == "apply_candidate":
        raise HTTPException(404, "可重复任务不存在")
    task = Task(
        task_type=original.task_type,
        platform=original.platform,
        platform_account_id=original.platform_account_id,
        resume_version_id=original.resume_version_id,
        strategy_id=original.strategy_id,
        strategy_snapshot=original.strategy_snapshot,
        input_json=original.input_json,
    )
    session.add(task)
    session.commit()
    session.refresh(task)
    return _task_dict(task)


@app.post("/api/candidates/{candidate_id}/approve", status_code=202)
def approve_candidate(candidate_id: int, session: SessionDep):
    candidate = session.get(TaskCandidate, candidate_id)
    if not candidate:
        raise HTTPException(404, "候选岗位不存在")
    if candidate.approval_status == "rejected":
        raise HTTPException(409, "候选岗位已拒绝")
    source_task = session.get(Task, candidate.task_id)
    task = Task(
        task_type="apply_candidate",
        platform=source_task.platform,
        platform_account_id=source_task.platform_account_id,
        resume_version_id=source_task.resume_version_id,
        strategy_id=source_task.strategy_id,
        strategy_snapshot=source_task.strategy_snapshot,
        input_json={"candidate_id": candidate.id},
    )
    candidate.approval_status = "queued"
    session.add(task)
    session.commit()
    session.refresh(task)
    return _task_dict(task)


@app.post("/api/candidates/{candidate_id}/reject")
def reject_candidate(candidate_id: int, session: SessionDep):
    candidate = session.get(TaskCandidate, candidate_id)
    if not candidate:
        raise HTTPException(404, "候选岗位不存在")
    candidate.approval_status = "rejected"
    session.commit()
    return _candidate_dict(candidate)


@app.get("/api/applications")
def list_applications(
    session: SessionDep,
    resume_version_id: int | None = None,
    platform: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
):
    query = select(ApplicationRecord).order_by(ApplicationRecord.applied_at.desc())
    if resume_version_id:
        query = query.where(
            ApplicationRecord.resume_version_id == resume_version_id
        )
    if platform:
        query = query.where(ApplicationRecord.platform == platform)
    items = session.scalars(query.limit(limit)).all()
    return [_application_dict(item) for item in items]


@app.patch("/api/applications/{application_id}/outcome")
def update_outcome(
    application_id: int, payload: OutcomeUpdate, session: SessionDep
):
    record = session.get(ApplicationRecord, application_id)
    if not record:
        raise HTTPException(404, "投递记录不存在")
    record.outcome_status = payload.status
    record.outcome_updated_at = utcnow()
    session.add(
        ApplicationOutcomeEvent(
            application_id=record.id,
            status=payload.status,
            note=payload.note,
        )
    )
    session.commit()
    return _application_dict(record)


@app.get("/api/dashboard")
def dashboard(session: SessionDep):
    application_total = session.scalar(select(func.count(ApplicationRecord.id))) or 0
    sent = session.scalar(
        select(func.count(ApplicationRecord.id)).where(
            ApplicationRecord.status.in_(["sent", "confirmed"])
        )
    ) or 0
    failed = session.scalar(
        select(func.count(ApplicationRecord.id)).where(
            ApplicationRecord.status == "failed"
        )
    ) or 0
    needs_human = session.scalar(
        select(func.count(Task.id)).where(Task.status == "needs_human")
    ) or 0
    outcome_rows = session.execute(
        select(ApplicationRecord.outcome_status, func.count(ApplicationRecord.id))
        .group_by(ApplicationRecord.outcome_status)
    ).all()
    by_resume = session.execute(
        select(
            ApplicationRecord.resume_version_id,
            func.count(ApplicationRecord.id),
        ).group_by(ApplicationRecord.resume_version_id)
    ).all()
    by_account = session.execute(
        select(
            ApplicationRecord.platform_account_id,
            func.count(ApplicationRecord.id),
        ).group_by(ApplicationRecord.platform_account_id)
    ).all()
    by_platform = session.execute(
        select(ApplicationRecord.platform, func.count(ApplicationRecord.id))
        .group_by(ApplicationRecord.platform)
    ).all()
    return {
        "application_total": application_total,
        "sent": sent,
        "failed": failed,
        "needs_human_tasks": needs_human,
        "outcomes": {key or "unknown": count for key, count in outcome_rows},
        "by_resume_version": {
            str(key or "unassigned"): count for key, count in by_resume
        },
        "by_account": {
            str(key or "unassigned"): count for key, count in by_account
        },
        "by_platform": {key: count for key, count in by_platform},
    }


FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount(
            "/assets",
            StaticFiles(directory=assets_dir),
            name="assets",
        )
    vendor_dir = FRONTEND_DIST / "vendor"
    if vendor_dir.exists():
        app.mount(
            "/vendor",
            StaticFiles(directory=vendor_dir),
            name="vendor",
        )


@app.get("/styles.css")
def styles():
    return FileResponse(FRONTEND_DIST / "styles.css")


@app.get("/interview-audio-worklet.js")
def interview_audio_worklet():
    return FileResponse(FRONTEND_DIST / "interview-audio-worklet.js")


@app.get("/app.js")
def app_script():
    return FileResponse(FRONTEND_DIST / "app.js")


@app.get("/")
def index():
    target = FRONTEND_DIST / "index.html"
    if not target.exists():
        return {
            "message": "Frontend is not built. Run npm install --offline && npm run build."
        }
    return FileResponse(target)


def run() -> None:
    import uvicorn

    uvicorn.run(
        "jobhunter.webapp:app",
        host=os.environ.get("JOBHUNTER_HOST", "127.0.0.1"),
        port=int(os.environ.get("JOBHUNTER_PORT", "8765")),
        reload=False,
    )


if __name__ == "__main__":
    run()

