from __future__ import annotations

import asyncio
import json
import random
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from jobhunter.core.base import JobPosting
from jobhunter.platforms.boss import BossZhipinAdapter
from jobhunter.platforms.liepin import LiepinAdapter
from jobhunter.platforms.zhilian import ZhilianAdapter

from .llm import MatchClient
from .matching import (
    MatchResult,
    MatchingService,
    title_reject_reason,
    title_relevance,
)
from .models import (
    ApplicationRecord,
    PlatformAccount,
    ResumeVersion,
    Strategy,
    Task,
    TaskCandidate,
    TaskEvent,
    utcnow,
)

AdapterFactory = Callable[[str, str], Any]
_TASK_CANCELLED = object()


def default_adapter_factory(platform: str, profile_dir: str):
    if platform == "boss":
        return BossZhipinAdapter(profile_dir=profile_dir)
    if platform == "zhilian":
        return ZhilianAdapter(profile_dir=profile_dir)
    if platform == "liepin":
        return LiepinAdapter(profile_dir=profile_dir)
    raise ValueError(f"平台不可用: {platform}")


class TaskExecutor:
    def __init__(
        self,
        session_factory: sessionmaker,
        llm: MatchClient | None,
        adapter_factory: AdapterFactory = default_adapter_factory,
    ):
        self.session_factory = session_factory
        self.matcher = MatchingService(llm)
        self.adapter_factory = adapter_factory

    def run(self, task_id: int) -> str:
        return asyncio.run(self._run(task_id))

    async def _run_cancellable(self, task_id: int, operation):
        operation_task = asyncio.create_task(operation)
        while True:
            done, _ = await asyncio.wait({operation_task}, timeout=0.5)
            if operation_task in done:
                return await operation_task

            # A long-lived SQLAlchemy session can keep a repeatable-read snapshot
            # on MySQL. Poll through a fresh short session so cancellation is
            # visible immediately.
            with self.session_factory() as cancel_session:
                cancel_requested = cancel_session.scalar(
                    select(Task.cancel_requested).where(Task.id == task_id)
                )
            if cancel_requested:
                operation_task.cancel()
                try:
                    await operation_task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
                return _TASK_CANCELLED

    async def _run(self, task_id: int) -> str:
        with self.session_factory() as session:
            task = session.get(Task, task_id)
            if task is None:
                raise ValueError(f"任务不存在: {task_id}")
            if task.status not in {"queued", "running"}:
                return task.status
            task.status = "running"
            task.started_at = task.started_at or utcnow()
            task.error = ""
            session.commit()
            self._event(session, task, "任务开始", event_type="started")
            account = session.get(PlatformAccount, task.platform_account_id)
            if account is None:
                return self._finish(session, task, "failed", "平台账号不存在")

            adapter = self.adapter_factory(account.platform, account.profile_dir)
            try:
                launched = await self._run_cancellable(task.id, adapter.launch())
                if launched is _TASK_CANCELLED:
                    return self._finish(session, task, "cancelled", "用户取消任务")
                login = await self._run_cancellable(
                    task.id,
                    adapter.ensure_login(
                        max_wait=int((task.input_json or {}).get("max_wait", 900))
                    ),
                )
                if login is _TASK_CANCELLED:
                    return self._finish(session, task, "cancelled", "用户取消任务")
                if not login.ok:
                    account.login_status = "needs_human"
                    account.last_checked_at = utcnow()
                    session.commit()
                    return self._finish(session, task, "needs_human", login.detail)
                account.login_status = "logged_in"
                account.last_checked_at = utcnow()
                session.commit()

                if task.task_type == "login":
                    return self._finish(session, task, "completed", "登录已确认")
                if task.task_type == "apply_candidate":
                    result = await self._run_cancellable(
                        task.id,
                        self._apply_existing_candidate(session, task, adapter),
                    )
                else:
                    result = await self._run_cancellable(
                        task.id,
                        self._run_job_task(session, task, adapter),
                    )
                if result is _TASK_CANCELLED:
                    return self._finish(session, task, "cancelled", "用户取消任务")
                return result
            except Exception as exc:
                return self._finish(
                    session, task, "failed", f"{type(exc).__name__}: {exc}"
                )
            finally:
                try:
                    await adapter.close()
                except Exception:
                    pass

    async def _run_job_task(self, session: Session, task: Task, adapter) -> str:
        account = session.get(PlatformAccount, task.platform_account_id)
        version = session.get(ResumeVersion, task.resume_version_id)
        stored_strategy = session.get(Strategy, task.strategy_id)
        if not version or not stored_strategy:
            return self._finish(session, task, "failed", "简历版本或策略不存在")
        strategy = Strategy(
            id=stored_strategy.id,
            name=stored_strategy.name,
            resume_id=stored_strategy.resume_id,
            config=dict(task.strategy_snapshot or stored_strategy.config),
        )
        payload = task.input_json or {}

        if task.task_type == "direct":
            jobs = await self._direct_jobs(session, task, adapter, payload)
        else:
            jobs = await self._search_jobs(session, task, adapter, payload, strategy)
        task.total = len(jobs)
        session.commit()
        if not jobs:
            return self._finish(session, task, "completed", "没有可分析的岗位")

        max_send = int(payload.get("max_send", strategy.config.get("max_send", 10)))
        dry_run = bool(payload.get("dry_run", False))
        sent_count = 0
        skipped_count = 0
        review_count = 0
        failed_count = 0
        interval = float(strategy.config.get("interval_seconds", 25))

        for index, job in enumerate(jobs, 1):
            session.refresh(task)
            if task.cancel_requested:
                task.stats_json = {
                    "sent": sent_count,
                    "review": review_count,
                    "skip": skipped_count,
                    "failed": failed_count,
                }
                return self._finish(session, task, "cancelled", "用户取消任务")
            account_scope = or_(
                ApplicationRecord.platform_account_id == account.id,
                and_(
                    ApplicationRecord.platform_account_id.is_(None),
                    ApplicationRecord.platform == account.platform,
                ),
            )
            existing_application = session.scalar(
                select(ApplicationRecord)
                .where(
                    account_scope,
                    ApplicationRecord.job_key == job.job_id[:128],
                    ApplicationRecord.status.not_in(
                        ["failed", "wrong_target", "wrong_jd"]
                    ),
                )
                .limit(1)
            )
            if existing_application is None:
                existing_application = session.scalar(
                    select(ApplicationRecord)
                    .where(
                        account_scope,
                        ApplicationRecord.title == job.title[:255],
                        ApplicationRecord.company == job.company[:255],
                        ApplicationRecord.status.not_in(
                            ["failed", "wrong_target", "wrong_jd"]
                        ),
                    )
                    .limit(1)
                )
            if existing_application is not None:
                result = MatchResult(
                    None,
                    0,
                    0,
                    "skip",
                    f"该账号已投递过，首次记录 #{existing_application.id}",
                    "",
                )
                candidate = self._store_candidate(session, task, job, result)
                candidate.application_status = "already_applied"
                candidate.application_detail = (
                    f"该账号已投递过，首次记录 #{existing_application.id}"
                )
                skipped_count += 1
                task.progress = int(index / max(1, len(jobs)) * 100)
                task.stats_json = {
                    "sent": sent_count,
                    "review": review_count,
                    "skip": skipped_count,
                    "failed": failed_count,
                }
                session.commit()
                self._event(
                    session,
                    task,
                    f"跳过已投递岗位：{job.title}",
                    event_type="dedupe",
                    payload={"candidate_id": candidate.id},
                )
                continue
            result = self.matcher.assess(session, version, strategy, job)
            candidate = self._store_candidate(session, task, job, result)
            if result.decision == "skip":
                skipped_count += 1
            elif result.decision == "review":
                review_count += 1
            elif dry_run:
                candidate.decision = "auto_apply"
                candidate.application_status = "dry_run"
            elif sent_count >= max_send:
                candidate.application_status = "not_sent_limit"
            else:
                sent = await self._send_candidate(
                    session, task, account, adapter, candidate, job, result.greeting
                )
                if sent:
                    sent_count += 1
                elif candidate.application_status == "needs_human":
                    task.stats_json = {
                        "sent": sent_count,
                        "review": review_count,
                        "skip": skipped_count,
                        "failed": failed_count,
                    }
                    return self._finish(
                        session, task, "needs_human", candidate.application_detail
                    )
                elif candidate.application_status == "not_sent_limit":
                    skipped_count += 1
                else:
                    failed_count += 1
                if sent and sent_count < max_send:
                    await asyncio.sleep(random.uniform(interval * 0.7, interval * 1.5))
            task.progress = int(index / max(1, len(jobs)) * 100)
            task.stats_json = {
                "sent": sent_count,
                "review": review_count,
                "skip": skipped_count,
                "failed": failed_count,
            }
            session.commit()
            self._event(
                session,
                task,
                f"已分析 {index}/{len(jobs)}：{job.title}",
                event_type="candidate",
                payload={
                    "candidate_id": candidate.id,
                    "decision": result.decision,
                    "score": result.final_score,
                },
            )

        task.progress = 100
        return self._finish(
            session,
            task,
            "completed",
            f"完成：投递 {sent_count}，审核 {review_count}，跳过 {skipped_count}，失败 {failed_count}",
        )

    async def _search_jobs(
        self, session: Session, task: Task, adapter, payload: dict, strategy: Strategy
    ) -> list[JobPosting]:
        config = strategy.config or {}
        keywords = payload.get("keywords") or config.get("search_keywords") or []
        if isinstance(keywords, str):
            keywords = [item.strip() for item in keywords.split(",") if item.strip()]
        city = payload.get("city", "")
        merged: dict[str, JobPosting] = {}
        seen_tc: set[tuple[str, str]] = set()
        for keyword in keywords:
            self._event(
                session,
                task,
                f"搜索关键词：{keyword} {city}".strip(),
                event_type="search",
            )
            found = await adapter.search_jobs(keyword, city=city)
            for job in found:
                key = (job.title.strip(), job.company.strip())
                if key in seen_tc:
                    continue
                seen_tc.add(key)
                reason = title_reject_reason(job, config)
                if reason:
                    continue
                merged.setdefault(job.job_id, job)
        jobs = sorted(merged.values(), key=title_relevance, reverse=True)
        max_fetch = int(payload.get("max_fetch", config.get("max_fetch", 30)))
        if hasattr(adapter, "enrich_details") and jobs:
            self._event(
                session,
                task,
                f"抓取 {min(len(jobs), max_fetch)} 个岗位的 JD",
                event_type="detail",
            )
            jobs = await adapter.enrich_details(jobs, max_items=max_fetch)
        unique: dict[str, JobPosting] = {}
        for job in jobs:
            unique.setdefault(job.job_id, job)
        return list(unique.values())

    async def _direct_jobs(
        self, session: Session, task: Task, adapter, payload: dict
    ) -> list[JobPosting]:
        if task.platform in {"boss", "liepin"}:
            job = JobPosting(
                platform=task.platform,
                job_id=f"direct:{payload.get('job_url', '')}",
                title=payload.get("direct_title", ""),
                company=payload.get("direct_company", ""),
                city=payload.get("city", ""),
                url=payload.get("job_url", ""),
                raw={"direct": True},
            )
            return [await adapter.get_job_detail(job)]
        job = JobPosting(
            platform="zhilian",
            job_id=f"direct:{payload.get('direct_company')}:{payload.get('direct_title')}",
            title=payload.get("direct_title", ""),
            company=payload.get("direct_company", ""),
            city=payload.get("city", ""),
            raw={"direct": True, "city": payload.get("city", "")},
        )
        info = await adapter.locate_direct(job)
        if not info.get("ok"):
            self._event(
                session,
                task,
                f"未找到定向岗位：{info.get('error', '')}",
                level="warning",
                event_type="direct",
            )
            return []
        panel = info.get("panel") or {}
        job.title = panel.get("title") or job.title
        job.company = panel.get("company") or job.company
        job.jd_text = panel.get("jd") or ""
        verified = len(job.jd_text.strip()) >= 40 and not (
            len(job.jd_text) < 500
            and len(re.findall(r"[。；;！!]", job.jd_text)) < 2
        )
        job.raw.update(
            {
                "idx": info.get("idx", 0),
                "keyword": info.get("keyword", ""),
                "city_code": adapter._city_param(job.city),
                "jd_verified": verified,
                "jd_error": "" if verified else "定向岗位 JD 不完整",
            }
        )
        return [job]

    def _store_candidate(self, session: Session, task: Task, job, result) -> TaskCandidate:
        candidate = session.scalar(
            select(TaskCandidate).where(
                TaskCandidate.task_id == task.id,
                TaskCandidate.job_key == job.job_id[:160],
            )
        )
        if candidate is None:
            candidate = TaskCandidate(
                task_id=task.id,
                platform=job.platform,
                job_key=job.job_id[:160],
                title=job.title[:255],
                company=job.company[:255],
            )
            session.add(candidate)
        assessment = result.assessment
        candidate.salary = job.salary[:96]
        candidate.city = job.city[:96]
        candidate.url = job.url[:1024]
        candidate.jd_text = job.jd_text
        candidate.jd_raw = str(job.raw.get("jd_raw", job.jd_text))
        candidate.jd_verified = bool(job.raw.get("jd_verified", True))
        candidate.rule_score = result.rule_score
        candidate.semantic_score = (
            assessment.semantic_score if assessment else None
        )
        candidate.final_score = result.final_score
        candidate.confidence = assessment.confidence if assessment else "low"
        candidate.evidence_coverage = (
            assessment.evidence_coverage if assessment else 0.0
        )
        candidate.decision = result.decision
        candidate.decision_reason = result.reason
        candidate.evidence_json = {
            "matched_evidence": assessment.matched_evidence if assessment else [],
            "reasoning": assessment.reasoning if assessment else result.llm_error,
            "greeting_evidence": (
                assessment.greeting_evidence if assessment else []
            ),
        }
        candidate.gaps_json = {
            "gaps": assessment.gaps if assessment else [],
            "blocking_gaps": assessment.blocking_gaps if assessment else [],
            "contradictions": assessment.contradictions if assessment else [],
        }
        candidate.greeting = result.greeting
        candidate.raw_json = _jsonable(job.raw)
        session.commit()
        return candidate

    async def _send_candidate(
        self,
        session: Session,
        task: Task,
        account: PlatformAccount,
        adapter,
        candidate: TaskCandidate,
        job: JobPosting,
        message: str,
    ) -> bool:
        shanghai = timezone(timedelta(hours=8))
        local_now = datetime.now(timezone.utc).astimezone(shanghai)
        today = (
            local_now.replace(hour=0, minute=0, second=0, microsecond=0)
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
        )
        daily = session.scalar(
            select(func.count(ApplicationRecord.id)).where(
                ApplicationRecord.platform_account_id == account.id,
                ApplicationRecord.applied_at >= today,
                ApplicationRecord.status.in_(["sent", "confirmed"]),
            )
        )
        daily_limit = int((task.strategy_snapshot or {}).get("daily_limit", 90))
        if int(daily or 0) >= daily_limit:
            candidate.application_status = "not_sent_limit"
            candidate.application_detail = "达到账号每日投递上限"
            session.commit()
            return False
        if (job.raw or {}).get("direct") and hasattr(adapter, "greet_direct"):
            result = await adapter.greet_direct(job, message)
        else:
            result = await adapter.greet(job, message)
        candidate.application_status = "sent" if result.ok else (
            "needs_human" if result.needs_human else "failed"
        )
        candidate.application_detail = result.detail
        session.add(
            ApplicationRecord(
                platform=job.platform,
                job_key=job.job_id[:128],
                title=job.title[:255],
                company=job.company[:255],
                score=candidate.final_score,
                priority=candidate.decision,
                greeting=message,
                status="sent" if result.ok else "failed",
                detail=result.detail[:2000],
                task_id=task.id,
                candidate_id=candidate.id,
                resume_version_id=task.resume_version_id,
                platform_account_id=task.platform_account_id,
                outcome_status="unknown",
            )
        )
        session.commit()
        self._event(
            session,
            task,
            f"{'已投递' if result.ok else '投递失败'}：{job.title}",
            level="info" if result.ok else "error",
            event_type="application",
            payload={"candidate_id": candidate.id, "detail": result.detail},
        )
        return result.ok

    async def _apply_existing_candidate(self, session, task, adapter) -> str:
        candidate_id = int((task.input_json or {}).get("candidate_id", 0))
        candidate = session.get(TaskCandidate, candidate_id)
        if candidate is None:
            return self._finish(session, task, "failed", "候选岗位不存在")
        if candidate.approval_status not in {"approved", "queued"}:
            return self._finish(session, task, "failed", "候选岗位尚未批准")
        raw = candidate.raw_json or {}
        job = JobPosting(
            platform=candidate.platform,
            job_id=candidate.job_key,
            title=candidate.title,
            company=candidate.company,
            salary=candidate.salary,
            city=candidate.city,
            jd_text=candidate.jd_text,
            url=candidate.url,
            raw=raw,
        )
        account = session.get(PlatformAccount, task.platform_account_id)
        sent = await self._send_candidate(
            session,
            task,
            account,
            adapter,
            candidate,
            job,
            candidate.greeting,
        )
        task.progress = 100
        task.total = 1
        if sent:
            candidate.approval_status = "applied"
            return self._finish(session, task, "completed", "人工批准岗位已投递")
        if candidate.application_status == "needs_human":
            return self._finish(
                session, task, "needs_human", candidate.application_detail
            )
        return self._finish(
            session, task, "failed", candidate.application_detail or "投递失败"
        )

    def _event(
        self,
        session: Session,
        task: Task,
        message: str,
        *,
        level: str = "info",
        event_type: str = "progress",
        payload: dict | None = None,
    ) -> None:
        session.add(
            TaskEvent(
                task_id=task.id,
                level=level,
                event_type=event_type,
                message=message,
                payload=payload or {},
            )
        )
        session.commit()

    def _finish(self, session: Session, task: Task, status: str, detail: str) -> str:
        task.status = status
        task.finished_at = utcnow()
        if status in {"failed", "needs_human"}:
            task.error = detail
        self._event(
            session,
            task,
            detail,
            level="error" if status == "failed" else "info",
            event_type="finished",
            payload={"status": status},
        )
        session.commit()
        return status


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))

