"""Tencent Cloud real-time ASR (WebSocket) adapter.

The interview assistant uses two independent Tencent ASR connections:

* channel 0 -> interviewer (system audio loopback)
* channel 1 -> candidate (microphone)

Keeping the streams separate is what makes "who is speaking" deterministic.
No voice-print / diarization model is needed when the sound-card routes are
correct.
"""
from __future__ import annotations

import asyncio
import array
import base64
import hashlib
import hmac
import json
import random
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

import websockets

ASR_HOST = "asr.cloud.tencent.com"
ASR_PATH = "/asr/v2"
PCM_BYTES_PER_SECOND = 16000 * 2  # 16 kHz, 16-bit, mono
RECONNECT_AFTER_SECONDS = 270  # keep below Tencent's 5-minute session limit

Emit = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True)
class TencentAsrConfig:
    app_id: str
    secret_id: str
    secret_key: str
    engine: str = "Hy-ASR-3.0-preview"
    hotword_id: str = ""
    hotword_list: str = ""
    vad_silence_ms: int = 600
    max_speak_ms: int = 20000

    @property
    def configured(self) -> bool:
        return bool(self.app_id and self.secret_id and self.secret_key)


def build_signed_url(
    config: TencentAsrConfig,
    voice_id: str,
    *,
    now: int | None = None,
    nonce: int | None = None,
    expired_seconds: int = 3600,
) -> str:
    """Build the signed Tencent real-time ASR WebSocket URL.

    Tencent signs the URL *without* the wss:// prefix and without the
    signature itself. The signature is HMAC-SHA1 + base64.
    """
    if not config.configured:
        raise ValueError("Tencent ASR 未配置 AppID / SecretID / SecretKey")

    timestamp = int(time.time()) if now is None else int(now)
    nonce_value = random.randint(100000, 999999999) if nonce is None else int(nonce)
    expired = timestamp + max(60, int(expired_seconds))

    params: dict[str, str] = {
        "secretid": config.secret_id,
        "timestamp": str(timestamp),
        "expired": str(expired),
        "nonce": str(nonce_value),
        "engine_model_type": config.engine,
        "voice_id": voice_id,
        "voice_format": "1",  # PCM
        "needvad": "1",
        "vad_silence_time": str(max(500, min(2000, config.vad_silence_ms))),
        "max_speak_time": str(max(5000, min(90000, config.max_speak_ms))),
        "filter_empty_result": "0",
        "word_info": "0",
    }
    if config.hotword_id:
        params["hotword_id"] = config.hotword_id
    if config.hotword_list:
        params["hotword_list"] = config.hotword_list

    sign_source = (
        f"{ASR_HOST}{ASR_PATH}/{config.app_id}?"
        + "&".join(f"{key}={params[key]}" for key in sorted(params))
    )
    digest = hmac.new(
        config.secret_key.encode("utf-8"),
        sign_source.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    signature = base64.b64encode(digest).decode("ascii")

    query = "&".join(
        f"{urllib.parse.quote(key, safe='')}={urllib.parse.quote(value, safe='')}"
        for key, value in sorted(params.items())
    )
    query += "&signature=" + urllib.parse.quote(signature, safe="")
    return f"wss://{ASR_HOST}{ASR_PATH}/{config.app_id}?{query}"


def parse_tencent_result(
    payload: dict[str, Any],
    *,
    channel: str,
    voice_id: str,
) -> dict[str, Any] | None:
    """Translate a Tencent ASR payload into the interview event format."""
    if payload.get("code") not in (0, None):
        return None
    result = payload.get("result") or {}
    text = str(result.get("voice_text_str") or "").strip()
    slice_type = int(result.get("slice_type") or 1)
    if not text:
        return None
    index = result.get("index", 0)
    return {
        "type": "transcript.final" if slice_type == 2 else "transcript.partial",
        "data": {
            "segment_id": f"{voice_id}:{index}",
            "channel": channel,
            "text": text,
            "start_ms": int(result.get("start_time") or 0),
            "end_ms": int(result.get("end_time") or 0),
            "confidence": None,
        },
    }


class TencentAsrChannel:
    """One Tencent ASR WebSocket bound to one audio channel."""

    def __init__(
        self,
        channel: str,
        config: TencentAsrConfig,
        emit: Emit,
    ) -> None:
        self.channel = channel
        self.config = config
        self.emit = emit
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=500)
        self._stopped = False
        self._paused = False
        self._task: asyncio.Task[None] | None = None
        self._ws: Any = None
        self._endpoint_task: asyncio.Task[None] | None = None
        self._last_partial: dict[str, Any] | None = None
        self._last_partial_at = 0.0
        self._last_voice_at = 0.0
        self._finalized_segments: set[str] = set()
        self._endpoint_delay = 0.9

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name=f"tencent-asr-{self.channel}")

    async def send(self, pcm: bytes) -> None:
        if self._stopped or self._paused or not pcm:
            return
        self._update_voice_activity(pcm)
        if self.queue.full():
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            self.queue.put_nowait(bytes(pcm))
        except asyncio.QueueFull:
            pass

    def pause(self) -> None:
        self._paused = True
        self._trim_queue(0)

    def resume(self) -> None:
        self._paused = False

    async def stop(self) -> None:
        self._stopped = True
        self._cancel_endpoint()
        try:
            self.queue.put_nowait(None)
        except asyncio.QueueFull:
            pass
        ws = self._ws
        if ws is not None:
            try:
                await ws.send(json.dumps({"type": "end"}))
                await ws.close()
            except Exception:
                pass
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def _run(self) -> None:
        backoff = 1.0
        while not self._stopped:
            self._trim_queue(100)
            self._cancel_endpoint()
            self._last_partial = None
            self._last_voice_at = time.monotonic()
            self._finalized_segments.clear()
            voice_id = uuid.uuid4().hex
            url = build_signed_url(self.config, voice_id)
            rotate: asyncio.Task[None] | None = None
            try:
                async with websockets.connect(
                    url,
                    max_size=8 * 1024 * 1024,
                    ping_interval=20,
                    ping_timeout=20,
                    close_timeout=3,
                ) as ws:
                    self._ws = ws
                    backoff = 1.0
                    rotate = asyncio.create_task(self._rotate(ws))
                    await self.emit(
                        {
                            "type": "asr.status",
                            "data": {"channel": self.channel, "state": "connected"},
                        }
                    )
                    sender = asyncio.create_task(self._send_loop(ws))
                    try:
                        async for raw in ws:
                            if self._stopped:
                                break
                            try:
                                payload = json.loads(raw)
                            except (TypeError, json.JSONDecodeError):
                                continue
                            if payload.get("code") not in (0, None):
                                await self.emit(
                                    {
                                        "type": "asr.error",
                                        "message": (
                                            f"{self.channel} ASR 错误 "
                                            f"{payload.get('code')}: {payload.get('message', '')}"
                                        ),
                                    }
                                )
                                break
                            event = parse_tencent_result(
                                payload, channel=self.channel, voice_id=voice_id
                            )
                            if event:
                                await self._handle_event(event)
                            if payload.get("final") == 1:
                                break
                    finally:
                        self._cancel_endpoint()
                        sender.cancel()
                        try:
                            await sender
                        except (asyncio.CancelledError, Exception):
                            pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if not self._stopped:
                    await self.emit(
                        {
                            "type": "asr.status",
                            "data": {
                                "channel": self.channel,
                                "state": "reconnecting",
                                "message": str(exc),
                            },
                        }
                    )
            finally:
                if rotate is not None:
                    rotate.cancel()
                    try:
                        await rotate
                    except (asyncio.CancelledError, Exception):
                        pass
                self._ws = None

            if self._stopped:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 5.0)

    async def _rotate(self, ws: Any) -> None:
        """Proactively reconnect before Tencent's 5-minute session limit."""
        await asyncio.sleep(RECONNECT_AFTER_SECONDS)
        try:
            await ws.close()
        except Exception:
            pass

    def _trim_queue(self, max_chunks: int) -> None:
        while self.queue.qsize() > max_chunks:
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def _handle_event(self, event: dict[str, Any]) -> None:
        data = event.get("data") or {}
        segment_id = str(data.get("segment_id") or "")
        if event.get("type") == "transcript.final":
            self._cancel_endpoint()
            if segment_id in self._finalized_segments:
                return
            self._finalized_segments.add(segment_id)
            await self.emit(event)
            return
        if segment_id in self._finalized_segments:
            return
        self._last_partial = event
        self._last_partial_at = time.monotonic()
        self._cancel_endpoint()
        self._endpoint_task = asyncio.create_task(self._endpoint_after())

    async def _endpoint_after(self) -> None:
        try:
            await asyncio.sleep(self._endpoint_delay)
            while not self._stopped:
                if self._last_partial is None:
                    return
                if (
                    time.monotonic() - self._last_partial_at
                    < self._endpoint_delay * 0.9
                ):
                    return
                if time.monotonic() - self._last_voice_at >= 0.6:
                    break
                if time.monotonic() - self._last_partial_at >= 6.0:
                    break
                await asyncio.sleep(0.1)
            if self._stopped or self._last_partial is None:
                return
            event = self._last_partial
            data = event.get("data") or {}
            segment_id = str(data.get("segment_id") or "")
            if segment_id in self._finalized_segments:
                return
            self._finalized_segments.add(segment_id)
            final_event = {**event, "type": "transcript.final"}
            await self.emit(final_event)
        except asyncio.CancelledError:
            raise
        except Exception:
            return

    def _update_voice_activity(self, pcm: bytes) -> None:
        if len(pcm) < 2:
            return
        samples = array.array("h")
        samples.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
        if not samples:
            return
        energy = sum(value * value for value in samples) / len(samples)
        # ~-40 dBFS; speech is normally well above this, room noise is below.
        if energy > (0.01 * 32768) ** 2:
            self._last_voice_at = time.monotonic()

    def _cancel_endpoint(self) -> None:
        task = self._endpoint_task
        self._endpoint_task = None
        if task is not None and not task.done():
            task.cancel()

    async def _send_loop(self, ws: Any) -> None:
        started = time.monotonic()
        sent_bytes = 0
        while not self._stopped:
            pcm = await self.queue.get()
            if pcm is None:
                break
            sent_bytes += len(pcm)
            # Tencent requires near 1:1 real-time upload. Pace queued audio so a
            # reconnect backlog cannot trigger error 4000.
            target = sent_bytes / PCM_BYTES_PER_SECOND
            delay = target - (time.monotonic() - started)
            if delay > 0:
                await asyncio.sleep(delay)
            await ws.send(pcm)


class TencentAsrSession:
    """Two Tencent ASR streams for interviewer / candidate."""

    def __init__(self, config: TencentAsrConfig, emit: Emit) -> None:
        self.config = config
        self.emit = emit
        self.channels = {
            "interviewer": TencentAsrChannel("interviewer", config, emit),
            "candidate": TencentAsrChannel("candidate", config, emit),
        }

    async def start(self) -> None:
        for channel in self.channels.values():
            await channel.start()

    async def send(self, channel_index: int, pcm: bytes) -> None:
        channel = "interviewer" if channel_index == 0 else "candidate"
        await self.channels[channel].send(pcm)

    def pause(self) -> None:
        for channel in self.channels.values():
            channel.pause()

    def resume(self) -> None:
        for channel in self.channels.values():
            channel.resume()

    async def stop(self) -> None:
        await asyncio.gather(
            *(channel.stop() for channel in self.channels.values()),
            return_exceptions=True,
        )
