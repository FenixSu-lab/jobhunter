from urllib.parse import parse_qs, urlparse

import asyncio

import jobhunter.interview.tencent_asr as tencent_asr
from jobhunter.interview.tencent_asr import (
    TencentAsrConfig,
    TencentAsrSession,
    build_signed_url,
    parse_tencent_result,
)


CONFIG = TencentAsrConfig(
    app_id="1250000000",
    secret_id="secret-id",
    secret_key="secret-key",
    engine="16k_zh_en",
    hotword_list="RAG|10,Agent|10",
)


def test_build_signed_url_is_deterministic_and_signed():
    first = build_signed_url(CONFIG, "voice-1", now=1700000000, nonce=12345)
    second = build_signed_url(CONFIG, "voice-1", now=1700000000, nonce=12345)
    assert first == second

    parsed = urlparse(first)
    assert parsed.scheme == "wss"
    assert parsed.netloc == "asr.cloud.tencent.com"
    assert parsed.path == "/asr/v2/1250000000"
    query = parse_qs(parsed.query)
    assert query["engine_model_type"] == ["16k_zh_en"]
    assert query["voice_format"] == ["1"]
    assert query["hotword_list"] == ["RAG|10,Agent|10"]
    assert query["signature"][0]


def test_parse_tencent_partial_and_final():
    partial = parse_tencent_result(
        {
            "code": 0,
            "result": {
                "slice_type": 1,
                "index": 2,
                "start_time": 1000,
                "end_time": 2200,
                "voice_text_str": "请介绍一个 RAG 项目",
            },
        },
        channel="interviewer",
        voice_id="v1",
    )
    assert partial["type"] == "transcript.partial"
    assert partial["data"]["channel"] == "interviewer"
    assert partial["data"]["segment_id"] == "v1:2"
    assert partial["data"]["text"].startswith("请介绍")

    final = parse_tencent_result(
        {
            "code": 0,
            "result": {
                "slice_type": 2,
                "index": 2,
                "start_time": 1000,
                "end_time": 2600,
                "voice_text_str": "请介绍一个 RAG 项目。",
            },
        },
        channel="interviewer",
        voice_id="v1",
    )
    assert final["type"] == "transcript.final"
    assert final["data"]["end_ms"] == 2600


def test_parse_ignores_errors_and_empty_results():
    assert parse_tencent_result({"code": 4002, "message": "bad"}, channel="candidate", voice_id="v") is None
    assert parse_tencent_result({"code": 0, "result": {"slice_type": 1, "voice_text_str": ""}}, channel="candidate", voice_id="v") is None


def test_session_routes_frames_by_channel(monkeypatch):
    sent = []

    class FakeChannel:
        def __init__(self, channel, config, emit):
            self.channel = channel

        async def start(self):
            return None

        async def send(self, pcm):
            sent.append((self.channel, pcm))

        def pause(self):
            return None

        def resume(self):
            return None

        async def stop(self):
            return None

    monkeypatch.setattr(tencent_asr, "TencentAsrChannel", FakeChannel)

    async def run():
        session = TencentAsrSession(CONFIG, emit=lambda event: asyncio.sleep(0))
        await session.send(0, b"interviewer")
        await session.send(1, b"candidate")

    asyncio.run(run())
    assert sent == [("interviewer", b"interviewer"), ("candidate", b"candidate")]
