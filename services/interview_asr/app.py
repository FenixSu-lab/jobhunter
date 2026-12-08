from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from dataclasses import dataclass, field

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from engine import AsrEngine

TOKEN = os.environ.get("INTERVIEW_ASR_TOKEN", "")
MAX_SESSIONS = int(os.environ.get("INTERVIEW_ASR_MAX_SESSIONS", "1"))
PARTIAL_SECONDS = float(os.environ.get("INTERVIEW_ASR_PARTIAL_SECONDS", "1.8"))
MIN_SEGMENT_SECONDS = float(os.environ.get("INTERVIEW_ASR_MIN_SEGMENT_SECONDS", "0.8"))
SILENCE_SECONDS = float(os.environ.get("INTERVIEW_ASR_SILENCE_SECONDS", "0.7"))
MAX_SEGMENT_SECONDS = float(os.environ.get("INTERVIEW_ASR_MAX_SEGMENT_SECONDS", "18"))

app = FastAPI(title="JobHunter Interview ASR")
engine = AsrEngine()
active_slots = asyncio.Semaphore(MAX_SESSIONS)


@dataclass
class ChannelState:
    channel: str
    segment_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    pcm: bytearray = field(default_factory=bytearray)
    segment_start_ms: int = 0
    total_samples: int = 0
    last_voice_sample: int = 0
    partial_task: asyncio.Task | None = None
    hotwords: str = ""

    @property
    def duration(self) -> float:
        return len(self.pcm) / 2 / 16000

    def reset(self) -> None:
        self.segment_id = uuid.uuid4().hex
        self.pcm.clear()
        self.segment_start_ms = int(self.total_samples / 16000 * 1000)
        self.last_voice_sample = self.total_samples


def _voice_ratio(pcm: bytes) -> float:
    if len(pcm) < 320:
        return 0.0
    pcm = pcm[: len(pcm) - (len(pcm) % 2)]
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    return rms


def _event(kind: str, state: ChannelState, text: str, final: bool) -> dict:
    end_ms = int(state.total_samples / 16000 * 1000)
    return {
        "type": "transcript.final" if final else "transcript.partial",
        "data": {
            "segment_id": state.segment_id,
            "channel": state.channel,
            "text": text,
            "start_ms": state.segment_start_ms,
            "end_ms": end_ms,
            "confidence": None,
        },
    }


async def _partial(websocket: WebSocket, state: ChannelState) -> None:
    if state.duration < MIN_SEGMENT_SECONDS:
        return
    snapshot = bytes(state.pcm)
    try:
        text = await asyncio.to_thread(engine.transcribe, snapshot, state.hotwords)
    except Exception as exc:
        await websocket.send_json({"type": "asr.error", "message": str(exc)})
        return
    if text:
        await websocket.send_json(_event("partial", state, text, False))


async def _final(websocket: WebSocket, state: ChannelState) -> None:
    if state.duration < MIN_SEGMENT_SECONDS:
        state.reset()
        return
    if state.partial_task and not state.partial_task.done():
        state.partial_task.cancel()
    snapshot = bytes(state.pcm)
    try:
        text = await asyncio.to_thread(engine.transcribe, snapshot, state.hotwords)
    except Exception as exc:
        await websocket.send_json({"type": "asr.error", "message": str(exc)})
        state.reset()
        return
    if text:
        await websocket.send_json(_event("final", state, text, True))
    state.reset()


@app.get("/healthz")
def health():
    return {
        "ok": True,
        "engine": "mock" if engine.model is None else engine.model_name,
        "active_limit": MAX_SESSIONS,
    }


@app.get("/readyz")
def ready():
    return {"ready": engine.model is not None or os.environ.get("INTERVIEW_ASR_ENGINE") == "mock"}


@app.websocket("/v1/asr/stream")
async def stream(websocket: WebSocket):
    authorization = websocket.headers.get("authorization", "")
    if TOKEN and authorization != f"Bearer {TOKEN}":
        await websocket.close(code=4401)
        return
    if active_slots.locked():
        await websocket.close(code=4429)
        return
    await active_slots.acquire()
    await websocket.accept()
    states = {
        "interviewer": ChannelState("interviewer"),
        "candidate": ChannelState("candidate"),
    }
    started = time.monotonic()
    paused = False
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                if paused:
                    continue
                payload = message["bytes"]
                if len(payload) < 3:
                    continue
                channel = states["interviewer" if payload[0] == 0 else "candidate"]
                pcm = payload[1:]
                pcm = pcm[: len(pcm) - (len(pcm) % 2)]
                channel.pcm.extend(pcm)
                channel.total_samples += len(pcm) // 2
                if _voice_ratio(pcm) >= 0.008:
                    channel.last_voice_sample = channel.total_samples

                silence_seconds = (
                    channel.total_samples - channel.last_voice_sample
                ) / 16000
                if (
                    channel.duration >= MAX_SEGMENT_SECONDS
                    or (
                        channel.duration >= MIN_SEGMENT_SECONDS
                        and silence_seconds >= SILENCE_SECONDS
                    )
                ):
                    await _final(websocket, channel)
                elif (
                    channel.duration >= MIN_SEGMENT_SECONDS
                    and (
                        channel.partial_task is None
                        or channel.partial_task.done()
                    )
                ):
                    channel.partial_task = asyncio.create_task(
                        _partial(websocket, channel)
                    )
                continue

            raw = message.get("text")
            if not raw:
                continue
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            event_type = event.get("type")
            if event_type == "stream.start":
                hotwords = event.get("hotwords") or ""
                for state in states.values():
                    state.hotwords = str(hotwords)
                await websocket.send_json(
                    {
                        "type": "asr.ready",
                        "engine": "mock" if engine.model is None else engine.model_name,
                        "session_id": event.get("session_id"),
                    }
                )
            elif event_type == "audio.pause":
                paused = True
            elif event_type == "audio.resume":
                paused = False
            elif event_type == "stream.stop":
                for state in states.values():
                    await _final(websocket, state)
                break
    except WebSocketDisconnect:
        pass
    finally:
        for state in states.values():
            if state.partial_task:
                state.partial_task.cancel()
        active_slots.release()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8766")))
