"""Check Tencent Cloud real-time ASR credentials without sending audio.

Usage:
    python tools/check_tencent_asr.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jobhunter.control.settings import get_setting
from jobhunter.interview.tencent_asr import TencentAsrConfig, build_signed_url

try:
    import websockets
except ImportError:
    raise SystemExit("缺少 websockets，请先 pip install websockets")


async def main() -> int:
    config = TencentAsrConfig(
        app_id=get_setting("TENCENT_ASR_APP_ID", "").strip(),
        secret_id=get_setting("TENCENT_ASR_SECRET_ID", "").strip(),
        secret_key=get_setting("TENCENT_ASR_SECRET_KEY", "").strip(),
        engine=get_setting("TENCENT_ASR_ENGINE", "Hy-ASR-3.0-preview").strip()
        or "Hy-ASR-3.0-preview",
        hotword_id=get_setting("TENCENT_ASR_HOTWORD_ID", "").strip(),
        hotword_list=get_setting("TENCENT_ASR_HOTWORD_LIST", "").strip(),
    )
    if not config.configured:
        print("未配置完整：需要 TENCENT_ASR_APP_ID / SECRET_ID / SECRET_KEY")
        return 2

    print(f"配置检查：AppID={config.app_id} engine={config.engine}")
    print("正在连接腾讯云 ASR（不发送音频）...")
    url = build_signed_url(config, "credential-check")
    try:
        async with websockets.connect(
            url,
            max_size=2 * 1024 * 1024,
            open_timeout=10,
            close_timeout=3,
        ) as ws:
            raw = await asyncio.wait_for(ws.recv(), timeout=10)
            payload = json.loads(raw)
            code = payload.get("code")
            print("握手返回：", json.dumps(payload, ensure_ascii=False))
            if code == 0:
                print("✅ 腾讯云 ASR 鉴权成功")
                return 0
            print("❌ 鉴权失败，错误码：", code, payload.get("message", ""))
            return 1
    except Exception as exc:
        print("❌ 连接失败：", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
