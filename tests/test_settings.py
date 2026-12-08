from jobhunter.control import settings


def test_deepseek_settings_are_persisted_without_plaintext_response(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("OTHER=value\n", encoding="utf-8")
    monkeypatch.setattr(settings, "ENV_PATH", env_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    monkeypatch.delenv("DEEPSEEK_BASE_URL", raising=False)

    status = settings.update_deepseek(
        api_key="sk-test-secret",
        model="deepseek-chat",
        base_url="https://api.deepseek.com/",
    )

    assert status["configured"] is True
    assert "sk-test-secret" not in str(status)
    assert "DEEPSEEK_API_KEY=sk-test-secret" in env_path.read_text(encoding="utf-8")
    assert "OTHER=value" in env_path.read_text(encoding="utf-8")


def test_interview_settings_are_persisted_and_validated(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    monkeypatch.setattr(settings, "ENV_PATH", env_path)
    monkeypatch.delenv("INTERVIEW_ASR_URL", raising=False)
    monkeypatch.delenv("INTERVIEW_ASR_TOKEN", raising=False)
    monkeypatch.delenv("INTERVIEW_RETENTION_DAYS", raising=False)

    status = settings.update_interview(
        asr_url="ws://100.64.0.5:8766/v1/asr/stream",
        asr_token="test-token",
        retention_days=99,
    )

    assert status["asr_url"].startswith("ws://100.64.0.5")
    assert status["token_configured"] is True
    assert status["retention_days"] == 30
    assert "test-token" not in str(status)
