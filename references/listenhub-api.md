# ListenHub OpenAPI Reference (SeedAudio 1.5, Cloud ASR, & Seedream 5.5)

All scripts in `scripts/` call the official ListenHub OpenAPI directly using Python's standard library (`urllib`), with zero third-party HTTP dependencies.

- **Base URL**: `https://api.marswave.ai/openapi` (override via `LISTENHUB_API_BASE` if needed)
- **Authentication**: `Authorization: Bearer $LISTENHUB_API_KEY`
- **Where to get a key**: Sign in to your personal ListenHub account (`https://listenhub.ai`) and create a key on the **API Keys** settings page (`lh_sk_...`).
- **Credential resolution order**:
  1. Environment variable `LISTENHUB_API_KEY`
  2. `~/.config/listenhub/openapi.json` (shared with `listenhub openapi config set-key`)

> Security rule: Never hardcode API keys in scripts, prompts, `drama.json`, or committed files. `.gitignore` ignores `.env*`, `*.key`, and `openapi.json` by default.

---

## 1. ListenHub Voice 1.5 (SeedAudio 1.5) — Primary Audio Engine

### Endpoints

| Method & Path | Purpose |
| --- | --- |
| `POST /v1/listenhub-voice/generate` | Submit async audio generation (`create`, `reference_video`, `dubbing`, `separate`). Default `model: "listenhub-voice-1.5"`. |
| `GET /v1/listenhub-voice/tasks/{taskId}` | Poll status (`pending` → `generating` → `uploading` → `success` / `failed`) and fetch `audioUrl` / `outputs[]`. |
| `POST /v1/listenhub-voice/tasks/{taskId}/retry` | Recover already-generated files for free when a failed task has `retryableOutput: true`. |
| `GET /v1/listenhub-voice/voices` | List built-in voice presets (`?keyword=...`). |
| `POST /v1/listenhub-voice/estimate-credits` | Estimate credits before creating (`{model, mode, durationHint}`). |

### Capabilities & Limits (`listenhub-voice-1.5`)

- **Modes**:
  - `create` (default): End-to-end audio drama — multi-speaker dialogue, acting direction, ambience, foley SFX, and BGM in a single take. Up to **360 seconds** (`durationHint: 1..360`).
  - `reference_video`: Re-dub or re-score an MP4/MOV video (4–360s, ≤200 MB). Optional `include: ["video_url"]`.
  - `dubbing`: Translate & dub Chinese/English video into 30 target languages (`zh, en, ja, ko, de, fr, pt-BR, es-ES, ...`). Forbids `text`, `voices`, `image`. Optional `glossaries` or `customSubtitle` (SRT), `dialogueEnhancement` (`off|low|medium|high`).
  - `separate`: Separate WAV/MP3 audio (2–360s, ≤90 MB) into stems described in `text`.
- **Prompt length**: `text` max **1400 characters**.
- **Voices**: Up to **6 voices** in 1.5 (max 3 in 1.0). Each item is strictly either:
  - `{"type": "speaker", "id": "<voice_id>"}` (no `url`)
  - `{"type": "reference", "url": "https://..."}` (WAV/MP3 only for 1.5; 2–30s each, ≤15 MiB, combined ≤180s; no `id`)
  - Reference voices and `image` are mutually exclusive.
- **Rate limit**: 5 requests/minute per user on `/generate`.
- **Billing** (rounded up, min 1 credit):
  - `create`: 30 credits / minute
  - `reference_video`: 180 credits / minute
  - `dubbing`: 120 credits / minute
  - `separate`: 10.5 credits / minute across total duration of all output tracks

### Common Error Codes (`33xxx`)

| Code | Meaning & Fix |
| --- | --- |
| `33002` | Built-in `speaker` ID not found — check `listenhub_voice.py voices`. |
| `33004` | Invalid parameter combination (e.g. `voices` + `image`, or mixing `id` and `url`). |
| `33005` | Too many voices (max 6 for 1.5, 3 for 1.0). |
| `33006` | Insufficient ListenHub credits. |
| `33007` | Rate limited (HTTP 429) — wait and retry. |
| `33015` | Reference audio format unsupported in 1.5 — convert to WAV/MP3 (no Ogg/Opus/PCM). |
| `33016` | Missing explicit spoken dialogue lines in prompt — add the actual words to speak. |
| `33018` | Reference audio clip must be 2–30s, total ≤180s. |
| `33019` | Cannot combine reference image and reference audio. |
| `33022–33025` | Reference image must be JPEG/PNG/WebP, ≤10 MiB, 300–6000px each side, aspect ratio 0.4–2.5. |

---

## 2. ListenHub Cloud Word-Level ASR (`audio-transcriptions`)

Used by `scripts/listenhub_voice.py transcribe` so users get word-level timestamps (`startMs`/`endMs`) for subtitle alignment even without local Whisper installed.

1. `POST /v1/audio-transcriptions/uploads` (`fileName`, `contentType`, `fileSize` ≤ 50 MiB) → returns `fileKey`, `presignedUrl`, `headers`.
2. `PUT <presignedUrl>` with raw audio bytes and returned `headers`.
3. `POST /v1/audio-transcriptions` (`fileKey`, `fileName`, `durationMs`, `idempotencyKey`, optional `terms[]` for character/place names).
4. Poll `GET /v1/audio-transcriptions/{taskId}` until `status == "completed"`.
5. `GET /v1/audio-transcriptions/{taskId}/transcript` → returns `sentences[]` with word-level `startMs`/`endMs`.
- **Billing**: 1 credit per started minute of audio duration; failed tasks are not charged.

---

## 3. ListenHub Image Generation (Default: Seedream 5.5)

Used by `scripts/listenhub_image.py`:

- **Endpoints**:
  - `POST /v1/images/generation` (sync)
  - `POST /v1/images/generation/estimate-credits` (quote only)
- **Required fields**: `provider`, `model` (no default on server — script defaults to `provider: "bytedance"`, `model: "seedream-5-5"`).
- **Seedream 5.5 (`seedream-5-5`)**:
  - Supports `1K` (6 credits) and `2K` (15 credits); does not support `4K`.
  - Up to **10 reference images** via `referenceImages`: local files are automatically base64-encoded into `{"inlineData": {"data": "...", "mimeType": "image/png"}}`; public URLs use `{"fileData": {"fileUri": "https://...", "mimeType": "image/png"}}`.
- **Alternative models supported by the same script**:
  - `--provider google --model gemini-nano-banana-2.1` (1K/2K/4K, up to 14 refs)
  - `--provider openai --model gpt-image-2` (1K/2K/4K, up to 4 refs)
