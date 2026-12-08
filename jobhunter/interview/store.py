from __future__ import annotations

import ctypes
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from jobhunter.control.database import get_data_dir

INTERVIEW_DIR = get_data_dir() / "interviews"
DB_PATH = INTERVIEW_DIR / "interviews.db"
KEY_PATH = INTERVIEW_DIR / "recording-key.bin"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    INTERVIEW_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialize() -> None:
    with _connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS interview_sessions (
                id TEXT PRIMARY KEY,
                application_id INTEGER,
                resume_version_id INTEGER,
                job_title TEXT NOT NULL DEFAULT '',
                company TEXT NOT NULL DEFAULT '',
                jd_text TEXT NOT NULL DEFAULT '',
                resume_text TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL DEFAULT 'live',
                status TEXT NOT NULL DEFAULT 'created',
                consent_confirmed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                started_at TEXT,
                ended_at TEXT,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS interview_transcripts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                segment_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                text TEXT NOT NULL,
                is_final INTEGER NOT NULL DEFAULT 0,
                start_ms INTEGER NOT NULL DEFAULT 0,
                end_ms INTEGER NOT NULL DEFAULT 0,
                confidence REAL,
                created_at TEXT NOT NULL,
                UNIQUE(session_id, channel, segment_id),
                FOREIGN KEY(session_id) REFERENCES interview_sessions(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS interview_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                transcript_id INTEGER,
                question TEXT NOT NULL,
                question_type TEXT NOT NULL DEFAULT '',
                confidence REAL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES interview_sessions(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS interview_suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id INTEGER NOT NULL,
                answer_30s TEXT NOT NULL,
                evidence_json TEXT NOT NULL DEFAULT '[]',
                gaps_json TEXT NOT NULL DEFAULT '[]',
                followups_json TEXT NOT NULL DEFAULT '[]',
                model TEXT NOT NULL DEFAULT '',
                latency_ms INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(question_id) REFERENCES interview_questions(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS interview_chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES interview_sessions(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS interview_recordings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                file_name TEXT NOT NULL,
                storage_name TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES interview_sessions(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_interview_transcripts_session
                ON interview_transcripts(session_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_interview_questions_session
                ON interview_questions(session_id, created_at);
            """
        )
        recording_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(interview_recordings)")
        }
        if "storage_name" not in recording_columns:
            db.execute(
                "ALTER TABLE interview_recordings ADD COLUMN storage_name TEXT NOT NULL DEFAULT ''"
            )


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def create_session(payload: dict[str, Any], retention_days: int = 7) -> dict[str, Any]:
    initialize()
    session_id = str(uuid.uuid4())
    created = now_iso()
    expires = (
        datetime.now(timezone.utc).replace(tzinfo=None)
        + timedelta(days=retention_days)
    ).isoformat(timespec="seconds")
    with _connect() as db:
        db.execute(
            """
            INSERT INTO interview_sessions (
                id, application_id, resume_version_id, job_title, company,
                jd_text, resume_text, mode, status, consent_confirmed,
                created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'created', ?, ?, ?)
            """,
            (
                session_id,
                payload.get("application_id"),
                payload.get("resume_version_id"),
                str(payload.get("job_title") or ""),
                str(payload.get("company") or ""),
                str(payload.get("jd_text") or ""),
                str(payload.get("resume_text") or ""),
                "practice" if payload.get("mode") == "practice" else "live",
                1 if payload.get("consent_confirmed") else 0,
                created,
                expires,
            ),
        )
    return get_session(session_id)


def get_session(session_id: str) -> dict[str, Any]:
    initialize()
    with _connect() as db:
        session = _row(
            db.execute(
                "SELECT * FROM interview_sessions WHERE id = ?", (session_id,)
            ).fetchone()
        )
        if session is None:
            raise KeyError(session_id)
        session["transcripts"] = [
            dict(row)
            for row in db.execute(
                """
                SELECT * FROM interview_transcripts
                WHERE session_id = ? ORDER BY created_at, id
                """,
                (session_id,),
            )
        ]
        session["questions"] = [
            dict(row)
            for row in db.execute(
                """
                SELECT * FROM interview_questions
                WHERE session_id = ? ORDER BY created_at, id
                """,
                (session_id,),
            )
        ]
        session["suggestions"] = [
            dict(row)
            for row in db.execute(
                """
                SELECT s.* FROM interview_suggestions s
                JOIN interview_questions q ON q.id = s.question_id
                WHERE q.session_id = ? ORDER BY s.created_at, s.id
                """,
                (session_id,),
            )
        ]
        session["chat_messages"] = [
            dict(row)
            for row in db.execute(
                """
                SELECT * FROM interview_chat_messages
                WHERE session_id = ? ORDER BY created_at, id
                """,
                (session_id,),
            )
        ]
        session["recordings"] = [
            dict(row)
            for row in db.execute(
                """
                SELECT * FROM interview_recordings
                WHERE session_id = ? ORDER BY created_at, id
                """,
                (session_id,),
            )
        ]
    for key in ("evidence_json", "gaps_json", "followups_json"):
        for item in session["suggestions"]:
            try:
                item[key.removesuffix("_json")] = json.loads(item.pop(key) or "[]")
            except json.JSONDecodeError:
                item[key.removesuffix("_json")] = []
    return session


def list_sessions(limit: int = 100) -> list[dict[str, Any]]:
    initialize()
    with _connect() as db:
        return [
            dict(row)
            for row in db.execute(
                """
                SELECT * FROM interview_sessions
                ORDER BY created_at DESC LIMIT ?
                """,
                (max(1, min(limit, 500)),),
            )
        ]


def update_session(session_id: str, **fields: Any) -> dict[str, Any]:
    allowed = {"status", "started_at", "ended_at"}
    values = {key: value for key, value in fields.items() if key in allowed}
    if values:
        assignments = ", ".join(f"{key} = ?" for key in values)
        with _connect() as db:
            db.execute(
                f"UPDATE interview_sessions SET {assignments} WHERE id = ?",
                (*values.values(), session_id),
            )
    return get_session(session_id)


def upsert_transcript(
    session_id: str,
    *,
    segment_id: str,
    channel: str,
    text: str,
    is_final: bool,
    start_ms: int,
    end_ms: int,
    confidence: float | None,
) -> dict[str, Any]:
    with _connect() as db:
        db.execute(
            """
            INSERT INTO interview_transcripts (
                session_id, segment_id, channel, text, is_final,
                start_ms, end_ms, confidence, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id, channel, segment_id) DO UPDATE SET
                text = excluded.text,
                is_final = excluded.is_final,
                start_ms = excluded.start_ms,
                end_ms = excluded.end_ms,
                confidence = excluded.confidence
            """,
            (
                session_id,
                segment_id,
                channel,
                text,
                int(is_final),
                start_ms,
                end_ms,
                confidence,
                now_iso(),
            ),
        )
        row = db.execute(
            """
            SELECT * FROM interview_transcripts
            WHERE session_id = ? AND channel = ? AND segment_id = ?
            """,
            (session_id, channel, segment_id),
        ).fetchone()
    return dict(row)


def add_question(
    session_id: str,
    *,
    transcript_id: int | None,
    question: str,
    question_type: str,
    confidence: float | None,
) -> dict[str, Any]:
    with _connect() as db:
        cursor = db.execute(
            """
            INSERT INTO interview_questions (
                session_id, transcript_id, question, question_type,
                confidence, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                transcript_id,
                question,
                question_type,
                confidence,
                now_iso(),
            ),
        )
        row = db.execute(
            "SELECT * FROM interview_questions WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def add_suggestion(
    question_id: int,
    *,
    answer_30s: str,
    evidence: list[str],
    gaps: list[str],
    followups: list[str],
    model: str,
    latency_ms: int,
) -> dict[str, Any]:
    with _connect() as db:
        cursor = db.execute(
            """
            INSERT INTO interview_suggestions (
                question_id, answer_30s, evidence_json, gaps_json,
                followups_json, model, latency_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                question_id,
                answer_30s,
                json.dumps(evidence, ensure_ascii=False),
                json.dumps(gaps, ensure_ascii=False),
                json.dumps(followups, ensure_ascii=False),
                model,
                latency_ms,
                now_iso(),
            ),
        )
        row = db.execute(
            "SELECT * FROM interview_suggestions WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    result = dict(row)
    for key in ("evidence_json", "gaps_json", "followups_json"):
        result[key.removesuffix("_json")] = json.loads(result.pop(key) or "[]")
    return result


def add_chat_message(session_id: str, role: str, content: str) -> dict[str, Any]:
    with _connect() as db:
        cursor = db.execute(
            """
            INSERT INTO interview_chat_messages (
                session_id, role, content, created_at
            ) VALUES (?, ?, ?, ?)
            """,
            (session_id, role, content, now_iso()),
        )
        row = db.execute(
            "SELECT * FROM interview_chat_messages WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


def recent_interviewer_text(session_id: str, limit: int = 12) -> str:
    with _connect() as db:
        rows = db.execute(
            """
            SELECT text FROM interview_transcripts
            WHERE session_id = ? AND channel = 'interviewer' AND is_final = 1
            ORDER BY created_at DESC, id DESC LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return "\n".join(row["text"] for row in reversed(rows))


def _dpapi(data: bytes, protect: bool) -> bytes:
    class DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    buffer = ctypes.create_string_buffer(data)
    input_blob = DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    output_blob = DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    function.argtypes = [
        ctypes.POINTER(DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DataBlob),
    ]
    function.restype = wintypes.BOOL
    description = "jobhunter interview recording key" if protect else None
    result = function(
        ctypes.byref(input_blob),
        description,
        None,
        None,
        None,
        0,
        ctypes.byref(output_blob),
    )
    if not result:
        raise OSError("Windows DPAPI operation failed")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)


def recording_key() -> bytes:
    INTERVIEW_DIR.mkdir(parents=True, exist_ok=True)
    if KEY_PATH.exists():
        stored = KEY_PATH.read_bytes()
        return _dpapi(stored, False) if os.name == "nt" else stored
    key = AESGCM.generate_key(bit_length=256)
    stored = _dpapi(key, True) if os.name == "nt" else key
    KEY_PATH.write_bytes(stored)
    if os.name != "nt":
        os.chmod(KEY_PATH, 0o600)
    return key


def save_recording(
    session_id: str,
    channel: str,
    file_name: str,
    mime_type: str,
    data: bytes,
) -> dict[str, Any]:
    session_dir = INTERVIEW_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    recording_id = uuid.uuid4().hex
    encrypted_path = session_dir / f"{recording_id}.enc"
    nonce = os.urandom(12)
    ciphertext = AESGCM(recording_key()).encrypt(nonce, data, session_id.encode())
    encrypted_path.write_bytes(nonce + ciphertext)
    with _connect() as db:
        cursor = db.execute(
            """
            INSERT INTO interview_recordings (
                session_id, channel, file_name, storage_name, mime_type, size_bytes,
                created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                channel,
                file_name,
                encrypted_path.name,
                mime_type,
                len(data),
                now_iso(),
                get_session(session_id)["expires_at"],
            ),
        )
        row = db.execute(
            "SELECT * FROM interview_recordings WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    result = dict(row)
    result["path"] = str(encrypted_path)
    return result


def read_recording(session_id: str, recording_id: int) -> tuple[dict[str, Any], bytes]:
    with _connect() as db:
        row = db.execute(
            """
            SELECT * FROM interview_recordings
            WHERE id = ? AND session_id = ?
            """,
            (recording_id, session_id),
        ).fetchone()
    if row is None:
        raise KeyError(recording_id)
    storage_name = row["storage_name"]
    target = INTERVIEW_DIR / session_id / storage_name if storage_name else None
    if target is None or not target.exists():
        raise FileNotFoundError(row["file_name"])
    payload = target.read_bytes()
    plaintext = AESGCM(recording_key()).decrypt(
        payload[:12], payload[12:], session_id.encode()
    )
    return dict(row), plaintext


def delete_session(session_id: str) -> None:
    with _connect() as db:
        db.execute("DELETE FROM interview_sessions WHERE id = ?", (session_id,))
    session_dir = INTERVIEW_DIR / session_id
    if session_dir.exists():
        for path in session_dir.iterdir():
            path.unlink(missing_ok=True)
        session_dir.rmdir()


def cleanup_expired(now: datetime | None = None) -> int:
    initialize()
    current = (now or datetime.now(timezone.utc).replace(tzinfo=None)).isoformat(
        timespec="seconds"
    )
    with _connect() as db:
        ids = [
            row["id"]
            for row in db.execute(
                "SELECT id FROM interview_sessions WHERE expires_at < ?", (current,)
            )
        ]
    for session_id in ids:
        delete_session(session_id)
    return len(ids)
