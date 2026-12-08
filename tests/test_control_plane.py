from __future__ import annotations

import asyncio
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text

from jobhunter.control.database import get_session_factory, reset_engine
from jobhunter.control.llm import MatchClient, build_match_prompt
from jobhunter.control.matching import MatchingService, evaluate_rules
from jobhunter.control.migrate import initialize_storage
from jobhunter.control.models import (
    ApplicationRecord,
    PlatformAccount,
    ResumeVersion,
    Strategy,
    Task,
    TaskCandidate,
)
from jobhunter.control.redaction import redact_resume
from jobhunter.control.schemas import MatchAssessment
from jobhunter.control.seed import build_seed_strategy
from jobhunter.control.task_runner import TaskExecutor
from jobhunter.control.worker import recover_interrupted_tasks
from jobhunter.core.base import ActionResult, JobPosting


@pytest.fixture()
def db(tmp_path, monkeypatch):
    path = tmp_path / "control.db"
    monkeypatch.setenv("JOBHUNTER_DATABASE_URL", f"sqlite+pysqlite:///{path}")
    monkeypatch.setenv("JOBHUNTER_DATA_DIR", str(tmp_path / "data"))
    reset_engine()
    initialize_storage(seed=True)
    yield path
    reset_engine()


def _client():
    from jobhunter.webapp import app

    return TestClient(app)


def _job(title="AI应用交付工程师", salary="20-30K", jd=None):
    return JobPosting(
        platform="fake",
        job_id="fake-job-1",
        title=title,
        company="示例科技",
        salary=salary,
        city="杭州",
        jd_text=jd
        or (
            "负责企业大模型 Agent 与 RAG 知识库交付，完成私有化部署、"
            "ERP/MES 系统集成和客户现场驻场，要求 Python、SQL、FastAPI，"
            "本科及以上学历，五年以上相关经验。"
        ),
        raw={"jd_verified": True},
    )


class FakeLLM(MatchClient):
    model_name = "fake-model"

    def __init__(
        self,
        semantic_score=90,
        coverage=0.9,
        confidence="high",
        model_name="fake-model",
    ):
        self.semantic_score = semantic_score
        self.coverage = coverage
        self.confidence = confidence
        self.model_name = model_name
        self.calls = 0

    def assess(self, *args, **kwargs):
        self.calls += 1
        return MatchAssessment(
            semantic_score=self.semantic_score,
            evidence_coverage=self.coverage,
            confidence=self.confidence,
            matched_evidence=["做过 RAG 知识库，服务 400 名用户"],
            gaps=[],
            blocking_gaps=[],
            contradictions=[],
            greeting="看了JD里RAG知识库这块，我做过400人使用的知识库并完成私有化部署，方便聊下吗",
            greeting_evidence=["做过 RAG 知识库，服务 400 名用户"],
            reasoning="核心要求均有简历证据",
        )


class FakeAdapter:
    def __init__(self, *args, **kwargs):
        self.greet_calls = []

    async def launch(self):
        return None

    async def ensure_login(self, max_wait=900):
        return ActionResult(True, "login", "already logged in")

    async def search_jobs(self, keyword, city="", page=1):
        return [_job()]

    async def enrich_details(self, jobs, max_items=30):
        return list(jobs)

    async def greet(self, job, message):
        self.greet_calls.append((job, message))
        return ActionResult(True, "greet", "已确认送达")

    async def close(self):
        return None


class SlowLoginAdapter(FakeAdapter):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.login_cancelled = False
        self.closed = False

    async def ensure_login(self, max_wait=900):
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.login_cancelled = True
            raise
        return ActionResult(True, "login", "already logged in")

    async def close(self):
        self.closed = True


def test_api_supports_resume_versioning_and_bindings(db):
    with _client() as client:
        resumes = client.get("/api/resumes").json()
        assert len(resumes) == 1
        assert resumes[0]["versions"][0]["version_no"] == 1
        resume_id = resumes[0]["id"]
        original_version = resumes[0]["versions"][0]

        response = client.patch(
            f"/api/resumes/{resume_id}",
            json={"draft_text": "新的第二方向简历正文", "direction": "数据产品"},
        )
        assert response.status_code == 200
        published = client.post(
            f"/api/resumes/{resume_id}/publish", json={}
        ).json()
        assert published["version_no"] == 2
        assert published["text"] == "新的第二方向简历正文"
        history = client.get("/api/resumes").json()[0]["versions"]
        assert history[-1]["text"] == original_version["text"]

        accounts = client.get("/api/accounts").json()
        assert {item["platform"] for item in accounts} == {
            "boss",
            "zhilian",
            "liepin",
        }
        binding = client.post(
            "/api/bindings",
            json={
                "resume_version_id": published["id"],
                "platform_account_id": accounts[0]["id"],
            },
        )
        assert binding.status_code == 201

        strategies = client.get("/api/strategies").json()
        task = client.post(
            "/api/tasks",
            json={
                "task_type": "search",
                "platform": accounts[0]["platform"],
                "platform_account_id": accounts[0]["id"],
                "resume_version_id": published["id"],
                "strategy_id": strategies[0]["id"],
                "keywords": ["FDE"],
                "city": "杭州",
                "dry_run": True,
            },
        )
        assert task.status_code == 201
        assert task.json()["status"] == "queued"
        with get_session_factory()() as session:
            stored = session.get(Task, task.json()["id"])
            original_threshold = stored.strategy_snapshot["auto_threshold"]

        client.patch(
            f"/api/strategies/{strategies[0]['id']}",
            json={
                "config": {
                    **strategies[0]["config"],
                    "auto_threshold": 99,
                }
            },
        )
        with get_session_factory()() as session:
            stored = session.get(Task, task.json()["id"])
            assert stored.strategy_snapshot["auto_threshold"] == original_threshold

        second_resume = client.post(
            "/api/resumes",
            json={
                "name": "数据产品方向",
                "direction": "企业数据产品",
                "draft_text": "数据平台与产品经验",
            },
        ).json()
        strategies_after = client.get("/api/strategies").json()
        assert any(
            strategy["resume_id"] == second_resume["id"]
            for strategy in strategies_after
        )


def test_matching_requires_evidence_for_automatic_apply(db):
    with get_session_factory()() as session:
        version = session.scalar(select(ResumeVersion).limit(1))
        strategy = session.scalar(select(Strategy).limit(1))
        job = _job()

        high = MatchingService(
            FakeLLM(semantic_score=80, model_name="fake-model-80")
        ).assess(
            session, version, strategy, job
        )
        assert high.decision == "auto_apply"
        assert high.assessment is not None

        below = MatchingService(
            FakeLLM(semantic_score=79, model_name="fake-model-79")
        ).assess(session, version, strategy, job)
        assert below.decision == "review"

        unsafe = MatchingService(
            FakeLLM(
                semantic_score=92,
                coverage=0.3,
                confidence="medium",
                model_name="fake-model-unsafe",
            )
        ).assess(session, version, strategy, job)
        assert unsafe.decision == "review"

        unavailable = MatchingService(None).assess(
            session, version, strategy, job
        )
        assert unavailable.decision == "review"
        assert "AI" in unavailable.reason


def test_rules_and_redaction():
    _, _, config, _ = build_seed_strategy()
    result = evaluate_rules(_job(), config)
    assert result.passed
    assert result.score > 0

    sales = _job(title="销售经理（工业AI）")
    assert not evaluate_rules(sales, config).passed

    safe, safe_content = redact_resume(
        "姓名：张三\n电话：13800138000\n曾在杭州示例科技有限公司负责项目。",
        {"experience": "在杭州示例科技有限公司做过项目，联系电话13800138000"},
    )
    assert "13800138000" not in safe
    assert "示例科技有限公司" not in safe
    assert "13800138000" not in str(safe_content)
    assert "示例科技有限公司" not in str(safe_content)
    prompt = str(
        build_match_prompt(
            safe,
            {"experience": safe},
            "AI交付工程师",
            "[招聘公司]",
            "负责 RAG 知识库交付。",
            config,
        )
    )
    assert "13800138000" not in prompt
    assert "示例科技有限公司" not in prompt


def _create_task(session, *, dry_run=False):
    account = session.scalar(
        select(PlatformAccount).where(PlatformAccount.platform == "boss")
    )
    version = session.scalar(select(ResumeVersion).limit(1))
    strategy = session.scalar(select(Strategy).limit(1))
    config = dict(strategy.config)
    config["interval_seconds"] = 0
    task = Task(
        task_type="search",
        platform="boss",
        platform_account_id=account.id,
        resume_version_id=version.id,
        strategy_id=strategy.id,
        strategy_snapshot=config,
        input_json={
            "keywords": ["FDE"],
            "city": "杭州",
            "max_send": 5,
            "max_fetch": 10,
            "dry_run": dry_run,
        },
    )
    session.add(task)
    session.commit()
    return task.id


def test_task_executor_auto_applies_and_deduplicates(db):
    llm = FakeLLM()
    adapter = FakeAdapter()
    with get_session_factory()() as session:
        task_id = _create_task(session)
        task = session.get(Task, task_id)
        task.strategy_snapshot["direction"] = "仅任务快照"
        session.commit()

    executor = TaskExecutor(
        get_session_factory(), llm, adapter_factory=lambda *_: adapter
    )
    first_status = executor.run(task_id)
    with get_session_factory()() as session:
        first_task = session.get(Task, task_id)
        assert first_status == "completed", first_task.error
    assert len(adapter.greet_calls) == 1

    with get_session_factory()() as session:
        task = session.get(Task, task_id)
        candidate = session.scalar(
            select(TaskCandidate).where(TaskCandidate.task_id == task_id)
        )
        application = session.scalar(select(ApplicationRecord).limit(1))
        assert task.stats_json["sent"] == 1
        assert candidate.application_status == "sent"
        assert application.resume_version_id == task.resume_version_id
        stored_strategy = session.get(Strategy, task.strategy_id)
        assert stored_strategy.config["direction"] != "仅任务快照"
        second_task_id = _create_task(session)

    assert executor.run(second_task_id) == "completed"
    assert len(adapter.greet_calls) == 1
    with get_session_factory()() as session:
        second = session.scalar(
            select(TaskCandidate).where(TaskCandidate.task_id == second_task_id)
        )
        assert second.application_status == "already_applied"


def test_task_can_be_cancelled_before_worker_claims_it(db):
    with _client() as client:
        accounts = client.get("/api/accounts").json()
        resumes = client.get("/api/resumes").json()
        strategy = client.get("/api/strategies").json()[0]
        created = client.post(
            "/api/tasks",
            json={
                "task_type": "search",
                "platform": accounts[0]["platform"],
                "platform_account_id": accounts[0]["id"],
                "resume_version_id": resumes[0]["versions"][0]["id"],
                "strategy_id": strategy["id"],
                "dry_run": True,
            },
        ).json()
        cancelled = client.post(f"/api/tasks/{created['id']}/cancel").json()
        assert cancelled["status"] == "cancelled"


def test_running_login_can_be_cancelled(db):
    adapter = SlowLoginAdapter()
    with get_session_factory()() as session:
        account = session.scalar(
            select(PlatformAccount).where(PlatformAccount.platform == "boss")
        )
        task = Task(
            task_type="login",
            platform="boss",
            platform_account_id=account.id,
            input_json={"max_wait": 30},
        )
        session.add(task)
        session.commit()
        task_id = task.id

    executor = TaskExecutor(
        get_session_factory(), None, adapter_factory=lambda *_: adapter
    )
    result = {}

    def run_executor():
        result["status"] = executor.run(task_id)

    thread = threading.Thread(target=run_executor)
    thread.start()
    time.sleep(0.2)
    with get_session_factory()() as session:
        task = session.get(Task, task_id)
        task.cancel_requested = True
        session.commit()
    thread.join(timeout=3)

    assert not thread.is_alive()
    assert result["status"] == "cancelled"
    assert adapter.login_cancelled
    assert adapter.closed
    with get_session_factory()() as session:
        task = session.get(Task, task_id)
        assert task.status == "cancelled"
        assert task.finished_at is not None


def test_worker_restart_preserves_running_cancel_request(db):
    with get_session_factory()() as session:
        account = session.scalar(
            select(PlatformAccount).where(PlatformAccount.platform == "boss")
        )
        task = Task(
            task_type="login",
            platform="boss",
            platform_account_id=account.id,
            status="running",
            cancel_requested=True,
        )
        session.add(task)
        session.commit()
        task_id = task.id

    assert recover_interrupted_tasks() == 1
    with get_session_factory()() as session:
        task = session.get(Task, task_id)
        assert task.status == "cancelled"
        assert task.finished_at is not None


def test_missing_ai_never_auto_applies(db):
    adapter = FakeAdapter()
    with get_session_factory()() as session:
        task_id = _create_task(session)
    executor = TaskExecutor(
        get_session_factory(), None, adapter_factory=lambda *_: adapter
    )
    assert executor.run(task_id) == "completed"
    assert not adapter.greet_calls
    with get_session_factory()() as session:
        candidate = session.scalar(
            select(TaskCandidate).where(TaskCandidate.task_id == task_id)
        )
        assert candidate.decision == "review"
        assert candidate.semantic_score is None


def test_review_candidate_can_be_approved_and_applied(db):
    adapter = FakeAdapter()
    with get_session_factory()() as session:
        task_id = _create_task(session)
    reviewer = TaskExecutor(
        get_session_factory(),
        FakeLLM(semantic_score=79, model_name="review-model"),
        adapter_factory=lambda *_: adapter,
    )
    review_status = reviewer.run(task_id)
    with get_session_factory()() as session:
        reviewed_task = session.get(Task, task_id)
        assert review_status == "completed", reviewed_task.error
    assert not adapter.greet_calls
    with get_session_factory()() as session:
        candidate = session.scalar(
            select(TaskCandidate).where(TaskCandidate.task_id == task_id)
        )
        candidate_id = candidate.id

    with _client() as client:
        approved = client.post(f"/api/candidates/{candidate_id}/approve")
        assert approved.status_code == 202
        approval_task_id = approved.json()["id"]

    apply_executor = TaskExecutor(
        get_session_factory(),
        FakeLLM(semantic_score=79, model_name="review-model"),
        adapter_factory=lambda *_: adapter,
    )
    assert apply_executor.run(approval_task_id) == "completed"
    assert len(adapter.greet_calls) == 1
    with _client() as client:
        applications = client.get("/api/applications").json()
        assert applications
        updated = client.patch(
            f"/api/applications/{applications[0]['id']}/outcome",
            json={"status": "interview", "note": "首轮沟通"},
        )
        assert updated.status_code == 200
        assert updated.json()["outcome_status"] == "interview"
        dashboard = client.get("/api/dashboard").json()
        assert dashboard["outcomes"]["interview"] == 1


def test_legacy_application_table_is_incrementally_upgraded(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    url = f"sqlite+pysqlite:///{path}"
    monkeypatch.setenv("JOBHUNTER_DATABASE_URL", url)
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE jh_applications (
                id INTEGER PRIMARY KEY,
                platform VARCHAR(32) NOT NULL,
                job_id INTEGER,
                job_key VARCHAR(128) NOT NULL,
                title VARCHAR(255) NOT NULL,
                company VARCHAR(255),
                score INTEGER,
                priority VARCHAR(16),
                greeting TEXT,
                status VARCHAR(32),
                detail TEXT,
                applied_at DATETIME
            )
        """))
    engine.dispose()
    reset_engine()
    initialize_storage(seed=False)
    upgraded = create_engine(url)
    columns = {item["name"] for item in inspect(upgraded).get_columns("jh_applications")}
    upgraded.dispose()
    reset_engine()
    assert {
        "task_id",
        "candidate_id",
        "resume_version_id",
        "platform_account_id",
        "outcome_status",
        "outcome_updated_at",
    }.issubset(columns)


def test_worker_recovers_interrupted_send_as_needs_human(db):
    with get_session_factory()() as session:
        task_id = _create_task(session)
        task = session.get(Task, task_id)
        task.status = "running"
        session.commit()

    assert recover_interrupted_tasks() == 1
    with get_session_factory()() as session:
        task = session.get(Task, task_id)
        assert task.status == "needs_human"
        assert "重复投递" in task.error


def test_resume_text_upload_is_parsed_into_draft(db):
    with _client() as client:
        resume_id = client.get("/api/resumes").json()[0]["id"]
        response = client.post(
            f"/api/resumes/{resume_id}/upload",
            files={
                "file": (
                    "second-direction.txt",
                    "技能\nPython SQL\n工作经历\n负责数据平台建设",
                    "text/plain",
                )
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert "负责数据平台建设" in body["resume"]["draft_text"]
        assert "Python SQL" in str(body["extracted"]["skills"])

