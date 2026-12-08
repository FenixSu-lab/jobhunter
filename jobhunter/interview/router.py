from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Any

import websockets
from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel, Field

from jobhunter.control.database import get_session_factory
from jobhunter.control.models import ApplicationRecord, ResumeVersion, TaskCandidate
from jobhunter.control.settings import get_setting

from . import store
from .coach import InterviewCoach, InterviewCoachError

router = APIRouter()


class InterviewCreate(BaseModel):
    application_id: int | None = None
    resume_version_id: int | None = None
    job_title: str = ""
    company: str = ""
    jd_text: str = ""
    mode: str = Field(default="live", pattern="^(live|practice)$")
    consent_confirmed: bool = False


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class _SocketHub:
    def __init__(self) -> None:
        self.connections: dict[str, set[WebSocket]] = defaultdict(set)
        self.lock = asyncio.Lock()

    async def add(self, session_id: str, socket: WebSocket) -> None:
        async with self.lock:
            self.connections[session_id].add(socket)

    async def remove(self, session_id: str, socket: WebSocket) -> None:
        async with self.lock:
            self.connections[session_id].discard(socket)

    async def broadcast(self, session_id: str, event: dict[str, Any]) -> None:
        async with self.lock:
            sockets = list(self.connections.get(session_id) or [])
        dead = []
        for socket in sockets:
            try:
                await socket.send_json(event)
            except Exception:
                dead.append(socket)
        if dead:
            async with self.lock:
                for socket in dead:
                    self.connections[session_id].discard(socket)


hub = _SocketHub()
question_tasks: dict[str, asyncio.Task] = {}


def _context(payload: InterviewCreate) -> dict[str, Any]:
    result = {
        "application_id": payload.application_id,
        "resume_version_id": payload.resume_version_id,
        "job_title": payload.job_title,
        "company": payload.company,
        "jd_text": payload.jd_text,
        "resume_text": "",
        "mode": payload.mode,
        "consent_confirmed": payload.consent_confirmed,
    }
    with get_session_factory()() as session:
        if payload.resume_version_id:
            version = session.get(ResumeVersion, payload.resume_version_id)
            if version:
                result["resume_text"] = version.text
        if payload.application_id:
            application = session.get(ApplicationRecord, payload.application_id)
            if application is None:
                raise HTTPException(404, "投递记录不存在")
            result["job_title"] = result["job_title"] or application.title
            result["company"] = result["company"] or application.company
            if application.candidate_id:
                candidate = session.get(TaskCandidate, application.candidate_id)
                if candidate:
                    result["job_title"] = result["job_title"] or candidate.title
                    result["company"] = result["company"] or candidate.company
                    result["jd_text"] = result["jd_text"] or candidate.jd_text
    return result


@router.post("/api/interviews", status_code=201)
def create_interview(payload: InterviewCreate):
    if payload.mode == "live" and not payload.consent_confirmed:
        raise HTTPException(400, "真实面试录音前必须确认已告知面试官")
    retention = int(get_setting("INTERVIEW_RETENTION_DAYS", "7"))
    return store.create_session(_context(payload), retention_days=retention)


@router.get("/api/interviews")
def list_interviews(limit: int = 100):
    store.cleanup_expired()
    return store.list_sessions(limit=limit)


@router.get("/api/interviews/{session_id}")
def get_interview(session_id: str):
    try:
        return store.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc


@router.post("/api/interviews/{session_id}/start")
def start_interview(session_id: str):
    try:
        return store.update_session(
            session_id, status="running", started_at=store.now_iso()
        )
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc


@router.post("/api/interviews/{session_id}/pause")
def pause_interview(session_id: str):
    try:
        return store.update_session(session_id, status="paused")
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc


@router.post("/api/interviews/{session_id}/resume")
def resume_interview(session_id: str):
    try:
        return store.update_session(session_id, status="running")
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc


@router.post("/api/interviews/{session_id}/stop")
def stop_interview(session_id: str):
    try:
        return store.update_session(
            session_id, status="completed", ended_at=store.now_iso()
        )
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc


@router.delete("/api/interviews/{session_id}", status_code=204)
def delete_interview(session_id: str):
    try:
        store.delete_session(session_id)
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc
    return Response(status_code=204)


@router.post("/api/interviews/{session_id}/chat")
async def chat_interview(session_id: str, payload: ChatRequest):
    try:
        session = store.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc
    store.add_chat_message(session_id, "user", payload.message)
    try:
        result, latency = await asyncio.to_thread(
            InterviewCoach().chat, session, payload.message
        )
    except InterviewCoachError as exc:
        raise HTTPException(503, str(exc)) from exc
    assistant = json.dumps(result, ensure_ascii=False)
    store.add_chat_message(session_id, "assistant", assistant)
    event = {
        "type": "chat.response",
        "data": result,
        "latency_ms": latency,
    }
    await hub.broadcast(session_id, event)
    return event


@router.post("/api/interviews/{session_id}/recordings", status_code=201)
async def upload_recording(
    session_id: str,
    channel: str = Form(...),
    file: UploadFile = File(...),
):
    try:
        store.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(404, "面试会话不存在") from exc
    if channel not in {"interviewer", "candidate"}:
        raise HTTPException(400, "录音频道无效")
    data = await file.read()
    if len(data) > 250 * 1024 * 1024:
        raise HTTPException(413, "单段录音不能超过 250MB")
    recording = store.save_recording(
        session_id,
        channel,
        file.filename or f"{channel}.webm",
        file.content_type or "audio/webm",
        data,
    )
    recording.pop("path", None)
    return recording


@router.get("/api/interviews/{session_id}/recordings/{recording_id}")
def download_recording(session_id: str, recording_id: int):
    try:
        metadata, data = store.read_recording(session_id, recording_id)
    except KeyError as exc:
        raise HTTPException(404, "录音不存在") from exc
    return Response(content=data, media_type=metadata["mime_type"])


def _remote_asr_url() -> str:
    url = get_setting("INTERVIEW_ASR_URL", "").strip()
    if not url:
        return ""
    if url.endswith("/v1/asr/stream"):
        return url
    return url.rstrip("/") + "/v1/asr/stream"


async def _schedule_question(session_id: str, text: str) -> None:
    current = question_tasks.get(session_id)
    if current and not current.done():
        current.cancel()

    async def worker() -> None:
        await asyncio.sleep(1.2)
        try:
            session = store.get_session(session_id)
            result, latency = await asyncio.to_thread(
                InterviewCoach().assess_question, session, text
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await hub.broadcast(
                session_id,
                {"type": "coach.error", "message": str(exc)},
            )
            return
        if not result.get("is_question"):
            return
        question = store.add_question(
            session_id,
            transcript_id=None,
            question=str(result.get("question") or text),
            question_type=str(result.get("question_type") or "other"),
            confidence=result.get("confidence"),
        )
        await hub.broadcast(session_id, {"type": "question.created", "data": question})
        suggestion = store.add_suggestion(
            question["id"],
            answer_30s=str(result.get("answer_30s") or ""),
            evidence=[str(value) for value in result.get("evidence") or []],
            gaps=[str(value) for value in result.get("gaps") or []],
            followups=[str(value) for value in result.get("followups") or []],
            model=InterviewCoach().model,
            latency_ms=latency,
        )
        await hub.broadcast(
            session_id,
            {
                "type": "suggestion.created",
                "data": suggestion,
                "question_id": question["id"],
            },
        )

    question_tasks[session_id] = asyncio.create_task(worker())


async def _persist_remote_event(session_id: str, event: dict[str, Any]) -> None:
    event_type = event.get("type")
    if event_type not in {"transcript.partial", "transcript.final"}:
        await hub.broadcast(session_id, event)
        return
    data = event.get("data") or {}
    row = store.upsert_transcript(
        session_id,
        segment_id=str(data.get("segment_id") or ""),
        channel=str(data.get("channel") or "interviewer"),
        text=str(data.get("text") or ""),
        is_final=event_type == "transcript.final",
        start_ms=int(data.get("start_ms") or 0),
        end_ms=int(data.get("end_ms") or 0),
        confidence=data.get("confidence"),
    )
    payload = {**event, "data": row}
    await hub.broadcast(session_id, payload)
    if (
        event_type == "transcript.final"
        and row["channel"] == "interviewer"
        and str(row["text"]).strip()
    ):
        await _schedule_question(session_id, str(row["text"]))


@router.websocket("/ws/interviews/{session_id}")
async def interview_socket(socket: WebSocket, session_id: str):
    try:
        session = store.get_session(session_id)
    except KeyError:
        await socket.close(code=4404)
        return
    await socket.accept()
    await hub.add(session_id, socket)
    await socket.send_json({"type": "session.snapshot", "data": session})

    upstream = None
    upstream_reader = None
    try:
        while True:
            message = await socket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                if upstream is not None:
                    await upstream.send(message["bytes"])
                continue
            raw = message.get("text")
            if not raw:
                continue
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            event_type = event.get("type")
            if event_type == "audio.start":
                remote_url = _remote_asr_url()
                if not remote_url:
                    await socket.send_json(
                        {
                            "type": "asr.error",
                            "message": "未配置 INTERVIEW_ASR_URL",
                        }
                    )
                    continue
                token = get_setting("INTERVIEW_ASR_TOKEN", "")
                headers = {"Authorization": f"Bearer {token}"} if token else {}
                upstream = await websockets.connect(
                    remote_url,
                    additional_headers=headers,
                    max_size=8 * 1024 * 1024,
                )
                await upstream.send(
                    json.dumps(
                        {
                            "type": "stream.start",
                            "session_id": session_id,
                            "sample_rate": 16000,
                            "encoding": "pcm_s16le",
                            "channels": {"0": "interviewer", "1": "candidate"},
                        }
                    )
                )

                async def read_remote(connection):
                    try:
                        async for payload in connection:
                            if isinstance(payload, bytes):
                                continue
                            try:
                                remote_event = json.loads(payload)
                            except json.JSONDecodeError:
                                continue
                            await _persist_remote_event(session_id, remote_event)
                    except Exception as exc:
                        await hub.broadcast(
                            session_id,
                            {"type": "asr.error", "message": str(exc)},
                        )

                upstream_reader = asyncio.create_task(read_remote(upstream))
                await socket.send_json({"type": "asr.ready"})
            elif event_type in {"audio.pause", "audio.resume", "stream.stop"}:
                if upstream is not None:
                    await upstream.send(raw)
            elif event_type == "session.pause":
                store.update_session(session_id, status="paused")
                if upstream is not None:
                    await upstream.send(json.dumps({"type": "audio.pause"}))
                await hub.broadcast(session_id, {"type": "session.paused"})
            elif event_type == "session.resume":
                store.update_session(session_id, status="running")
                if upstream is not None:
                    await upstream.send(json.dumps({"type": "audio.resume"}))
                await hub.broadcast(session_id, {"type": "session.resumed"})
            elif event_type == "session.stop":
                if upstream is not None:
                    await upstream.send(json.dumps({"type": "stream.stop"}))
                    if upstream_reader:
                        try:
                            await asyncio.wait_for(upstream_reader, timeout=4)
                        except (asyncio.TimeoutError, Exception):
                            pass
                store.update_session(
                    session_id, status="completed", ended_at=store.now_iso()
                )
                await hub.broadcast(session_id, {"type": "session.stopped"})
            elif event_type == "manual.transcript":
                text = str(event.get("text") or "").strip()
                if text:
                    fake_event = {
                        "type": "transcript.final",
                        "data": {
                            "segment_id": event.get("segment_id") or "manual",
                            "channel": event.get("channel") or "interviewer",
                            "text": text,
                        },
                    }
                    await _persist_remote_event(session_id, fake_event)
            elif event_type == "chat.request":
                text = str(event.get("message") or "").strip()
                if text:
                    store.add_chat_message(session_id, "user", text)
                    try:
                        result, latency = await asyncio.to_thread(
                            InterviewCoach().chat,
                            store.get_session(session_id),
                            text,
                        )
                        store.add_chat_message(
                            session_id,
                            "assistant",
                            json.dumps(result, ensure_ascii=False),
                        )
                        await socket.send_json(
                            {
                                "type": "chat.response",
                                "data": result,
                                "latency_ms": latency,
                            }
                        )
                    except Exception as exc:
                        await socket.send_json(
                            {"type": "coach.error", "message": str(exc)}
                        )
    except WebSocketDisconnect:
        pass
    finally:
        await hub.remove(session_id, socket)
        if upstream_reader:
            upstream_reader.cancel()
        if upstream:
            await upstream.close()
