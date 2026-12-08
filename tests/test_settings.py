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
    monkeypatch.delenv("TENCENT_ASR_APP_ID", raising=False)
    monkeypatch.delenv("TENCENT_ASR_SECRET_ID", raising=False)
    monkeypatch.delenv("TENCENT_ASR_SECRET_KEY", raising=False)
    monkeypatch.delenv("TENCENT_ASR_ENGINE", raising=False)
    monkeypatch.delenv("TENCENT_ASR_HOTWORD_ID", raising=False)
    monkeypatch.delenv("INTERVIEW_RETENTION_DAYS", raising=False)

    status = settings.update_interview(
        app_id="1250000000",
        secret_id="secret-id",
        secret_key="secret-key",
        engine="16k_zh_en",
        hotword_id="hotword-table",
        retention_days=99,
    )

    assert status["provider"] == "tencent"
    assert status["configured"] is True
    assert status["app_id"] == "1250000000"
    assert status["secret_id_configured"] is True
    assert status["secret_key_configured"] is True
    assert status["retention_days"] == 30
    assert "secret-key" not in str(status)
    text = env_path.read_text(encoding="utf-8")
    assert "TENCENT_ASR_SECRET_KEY=secret-key" in text
    assert "TENCENT_ASR_HOTWORD_ID=hotword-table" in text
