from datetime import datetime, timedelta

from jobhunter.interview import coach, store


def _setup_store(tmp_path, monkeypatch):
    root = tmp_path / "interviews"
    monkeypatch.setattr(store, "INTERVIEW_DIR", root)
    monkeypatch.setattr(store, "DB_PATH", root / "interviews.db")
    monkeypatch.setattr(store, "KEY_PATH", root / "recording-key.bin")
    store.initialize()


def test_interview_store_recording_and_cleanup(tmp_path, monkeypatch):
    _setup_store(tmp_path, monkeypatch)
    session = store.create_session(
        {
            "job_title": "AI平台工程师",
            "company": "示例公司",
            "jd_text": "负责企业数字化与Agent交付。",
            "resume_text": "有RAG和ERP交付经验。",
            "mode": "practice",
            "consent_confirmed": True,
        },
        retention_days=7,
    )
    transcript = store.upsert_transcript(
        session["id"],
        segment_id="seg-1",
        channel="interviewer",
        text="请介绍你做过的一个Agent项目。",
        is_final=True,
        start_ms=1000,
        end_ms=3500,
        confidence=0.9,
    )
    question = store.add_question(
        session["id"],
        transcript_id=transcript["id"],
        question=transcript["text"],
        question_type="project",
        confidence=0.92,
    )
    suggestion = store.add_suggestion(
        question["id"],
        answer_30s="我做过企业内网的Agent项目。",
        evidence=["ERP数据集成", "RAG知识库"],
        gaps=[],
        followups=["如何控制SQL安全？"],
        model="test-model",
        latency_ms=1200,
    )
    assert suggestion["evidence"] == ["ERP数据集成", "RAG知识库"]

    recording = store.save_recording(
        session["id"],
        "candidate",
        "candidate.webm",
        "audio/webm",
        b"encrypted-test-audio",
    )
    metadata, data = store.read_recording(session["id"], recording["id"])
    assert metadata["channel"] == "candidate"
    assert data == b"encrypted-test-audio"
    assert not any(
        path.suffix == ".webm"
        for path in store.INTERVIEW_DIR.rglob("*")
        if path.is_file()
    )

    removed = store.cleanup_expired(
        now=datetime.now() + timedelta(days=8)
    )
    assert removed == 1
    assert store.list_sessions() == []


def test_interview_coach_redacts_sensitive_text(monkeypatch):
    captured = {}

    def fake_request(self, messages):
        captured["messages"] = messages
        return {
            "is_question": True,
            "question": "介绍一下项目",
            "question_type": "project",
            "confidence": 0.9,
            "answer_30s": "我做过企业交付。",
            "evidence": ["ERP交付"],
            "gaps": [],
            "followups": [],
        }, 800

    monkeypatch.setattr(coach.InterviewCoach, "_request", fake_request)
    monkeypatch.setattr(coach, "recent_interviewer_text", lambda session_id: "联系我 13800138000")
    session = {
        "id": "s1",
        "job_title": "实施工程师",
        "jd_text": "联系 a@b.com",
        "resume_text": "手机号 13800138000，网站 https://example.com",
    }

    result, latency = coach.InterviewCoach().assess_question(session, "介绍一下项目")

    prompt = captured["messages"][1]["content"]
    assert result["is_question"] is True
    assert latency == 800
    assert "13800138000" not in prompt
    assert "a@b.com" not in prompt
    assert "[PHONE]" in prompt
    assert "[EMAIL]" in prompt
