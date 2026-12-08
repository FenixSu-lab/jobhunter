# Interview ASR

> **Legacy / not used in production.** The interview assistant now uses
> Tencent Cloud real-time ASR 2.0. This CPU FunASR service is kept only for
> offline experiments and is not part of the live interview path.

CPU-only Chinese streaming transcription over a Tailscale-private WebSocket.

## Start

```bash
cp .env.example .env
# Set INTERVIEW_ASR_TOKEN to a long random value.
docker compose up -d --build
docker compose logs -f
```

The default endpoint is `ws://<tailscale-ip>:8766/v1/asr/stream`.
Do not expose port 8766 publicly.

## Protocol

1. Send JSON:

```json
{"type":"stream.start","session_id":"...","sample_rate":16000,"encoding":"pcm_s16le"}
```

2. Send binary frames: one channel byte followed by little-endian PCM16.
   - `0`: interviewer/system audio
   - `1`: candidate/microphone
3. Receive `transcript.partial` and `transcript.final` JSON events.
4. Send `audio.pause`, `audio.resume`, or `stream.stop`.

The server keeps audio only in a short memory buffer and never writes it to disk.
