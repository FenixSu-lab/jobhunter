from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .database import BASE_DIR

ENV_PATH = Path(BASE_DIR) / ".env"


def _read_env() -> dict[str, str]:
    if not ENV_PATH.exists():
        return {}
    values: dict[str, str] = {}
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def get_setting(name: str, default: str = "") -> str:
    env_value = os.environ.get(name, "")
    if env_value:
        return env_value
    return _read_env().get(name, default)


def deepseek_status() -> dict:
    key = get_setting("DEEPSEEK_API_KEY")
    return {
        "configured": bool(key),
        "model": get_setting("DEEPSEEK_MODEL", "deepseek-chat"),
        "base_url": get_setting(
            "DEEPSEEK_BASE_URL",
            "https://api.deepseek.com",
        ),
        "env_path": str(ENV_PATH),
    }


def interview_status() -> dict:
    app_id = get_setting("TENCENT_ASR_APP_ID", "")
    secret_id = get_setting("TENCENT_ASR_SECRET_ID", "")
    secret_key = get_setting("TENCENT_ASR_SECRET_KEY", "")
    return {
        "provider": "tencent",
        "configured": bool(app_id and secret_id and secret_key),
        "app_id": app_id,
        "secret_id_configured": bool(secret_id),
        "secret_key_configured": bool(secret_key),
        "engine": get_setting("TENCENT_ASR_ENGINE", "Hy-ASR-3.0-preview"),
        "hotword_id": get_setting("TENCENT_ASR_HOTWORD_ID", ""),
        "retention_days": int(get_setting("INTERVIEW_RETENTION_DAYS", "7")),
    }


def update_interview(
    *,
    app_id: str | None = None,
    secret_id: str = "",
    secret_key: str = "",
    engine: str | None = None,
    hotword_id: str | None = None,
    retention_days: int | None = None,
    clear_secret_key: bool = False,
) -> dict:
    updates: dict[str, str] = {}
    if app_id is not None:
        updates["TENCENT_ASR_APP_ID"] = app_id.strip()
    if secret_id.strip():
        updates["TENCENT_ASR_SECRET_ID"] = secret_id.strip()
    if clear_secret_key:
        updates["TENCENT_ASR_SECRET_KEY"] = ""
    elif secret_key.strip():
        updates["TENCENT_ASR_SECRET_KEY"] = secret_key.strip()
    if engine is not None and engine.strip():
        updates["TENCENT_ASR_ENGINE"] = engine.strip()
    if hotword_id is not None:
        updates["TENCENT_ASR_HOTWORD_ID"] = hotword_id.strip()
    if retention_days is not None:
        updates["INTERVIEW_RETENTION_DAYS"] = str(
            min(30, max(0, int(retention_days)))
        )

    _write_env(updates)
    return interview_status()


def _write_env(updates: dict[str, str]) -> None:
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    seen: set[str] = set()
    output: list[str] = []
    for line in lines:
        text = line.strip()
        if text and not text.startswith("#") and "=" in text:
            key = text.split("=", 1)[0].strip()
            if key in updates:
                output.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        output.append(line)
    for key, value in updates.items():
        if key not in seen:
            output.append(f"{key}={value}")

    ENV_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=ENV_PATH.parent,
        prefix=".env-",
        delete=False,
    )
    try:
        handle.write("\n".join(output).rstrip() + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        os.replace(handle.name, ENV_PATH)
    finally:
        if not handle.closed:
            handle.close()
        if os.path.exists(handle.name):
            os.unlink(handle.name)
    for key, value in updates.items():
        os.environ[key] = value


def update_deepseek(
    *,
    api_key: str = "",
    model: str | None = None,
    base_url: str | None = None,
    clear_api_key: bool = False,
) -> dict:
    updates: dict[str, str] = {}
    if clear_api_key:
        updates["DEEPSEEK_API_KEY"] = ""
    elif api_key.strip():
        updates["DEEPSEEK_API_KEY"] = api_key.strip()
    if model is not None and model.strip():
        updates["DEEPSEEK_MODEL"] = model.strip()
    if base_url is not None and base_url.strip():
        updates["DEEPSEEK_BASE_URL"] = base_url.strip().rstrip("/")

    _write_env(updates)
    return deepseek_status()

