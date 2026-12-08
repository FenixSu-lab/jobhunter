from __future__ import annotations

import os
import threading

import numpy as np


class AsrEngine:
    """CPU FunASR engine with a deterministic test fallback."""

    def __init__(self) -> None:
        self.model_name = os.environ.get(
            "INTERVIEW_ASR_MODEL",
            "paraformer-zh",
        )
        self.lock = threading.Lock()
        self.model = None
        if os.environ.get("INTERVIEW_ASR_ENGINE", "funasr") == "mock":
            return
        from funasr import AutoModel

        self.model = AutoModel(
            model=self.model_name,
            vad_model=os.environ.get("INTERVIEW_ASR_VAD_MODEL", "fsmn-vad"),
            punc_model=os.environ.get("INTERVIEW_ASR_PUNC_MODEL", "ct-punc"),
            device="cpu",
            disable_update=True,
        )

    def transcribe(self, pcm16: bytes, hotwords: str = "") -> str:
        if not pcm16:
            return ""
        if self.model is None:
            samples = np.frombuffer(pcm16, dtype=np.int16)
            return f"[mock transcript: {len(samples) / 16000:.1f}s]"
        audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        kwargs = {
            "input": audio,
            "batch_size_s": 40,
            "cache": {},
        }
        if hotwords:
            kwargs["hotword"] = hotwords
        with self.lock:
            result = self.model.generate(**kwargs)
        if not result:
            return ""
        return str(result[0].get("text") or "").strip()
