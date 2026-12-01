---
name: listenhub-audio-drama
description: "Turn a novel chapter, story text, or script into a 1080p illustrated motion-comic / audio-drama video by prioritizing the ListenHub SeedAudio 1.5 OpenAPI (`listenhub-voice-1.5`) for single-pass multi-voice dialogue, acting, ambience, SFX, and BGM, paired with ListenHub Seedream 5.5 layered stills, cloud word-level ASR alignment, deterministic HTML/JS puppet motion, and local Chrome CDP + FFmpeg rendering. Use when the user asks to turn a novel or story into an audio drama or motion comic video, generate SeedAudio 1.5 audio via ListenHub API, illustrate a radio play, or says \"小说转广播剧\", \"一键直出广播漫剧\", \"用 ListenHub SeedAudio 做漫剧\", \"广播剧配画面\", \"听书配动画\", or \"audio drama video\"."
license: MIT
---

# ListenHub Audio Drama (SeedAudio 1.5 First)

Produce complete 1080p illustrated motion-comic / audio-drama videos at a fraction of video-model cost:

1. **Prioritize ListenHub SeedAudio 1.5 (`listenhub-voice-1.5`) OpenAPI** to generate a single continuous take with multi-character acting, room ambience, foley SFX, and BGM (up to 360s, up to 6 reference voices).
2. **Generate consistent layered stills** via ListenHub OpenAPI (`seedream-5-5` by default, using local character-sheet reference images).
3. **Align every line deterministically** via ListenHub Cloud ASR (`audio-transcriptions`) → local `whisper-cli` → zero-dependency 50ms RMS envelope fallback.
4. **Animate with pure time functions (`render(t)`)** in an HTML stage and render straight to 1080p MP4 via local headless Chrome CDP + FFmpeg pipe, protected by an automatic pre-render non-blank visual guard.

## Prerequisites & API Key Setup

Never hardcode or commit API keys. Ask the user to obtain their personal key from their **ListenHub account (API Keys settings)** and export it in their shell:

```bash
export LISTENHUB_API_KEY="lh_sk_your_key_here"
```

Alternatively, `scripts/listenhub_client.py` also reads `~/.config/listenhub/openapi.json` (written by `listenhub openapi config set-key`). Run the environment check first:

```bash
python3 scripts/check_env.py
```

Required local tools: Python 3.9+, `Pillow`, `numpy`, `ffmpeg`/`ffprobe`, and Chrome/Chromium.

## Core Workflow

### Step 1: Choose Style & Initialize Project

Pick one of the 7 presets in `assets/styles.json` (default: `copperplate`; see [references/styles.md](./references/styles.md)):
`copperplate` | `ink-shadow` | `papercut` | `storybook-cel` | `noir-manga` | `woodcut` | `oil-storybook`.

```bash
python3 scripts/init_project.py init my-drama \
  --title "Story Title" \
  --subtitle "Episode 1" \
  --style copperplate
```

### Step 2: Build & Lint a Verbatim SeedAudio 1.5 Script

Never re-type long source prose from memory. Put `{{start~end}}` verbatim anchors in a template and let `script_builder.py` fill and verify them against the source text:

```bash
python3 scripts/script_builder.py fill source.txt my-drama/prompts/part1.tpl.txt --out-dir my-drama/prompts
python3 scripts/script_builder.py check source.txt my-drama/prompts/part1.txt
python3 scripts/script_builder.py to-seedaudio my-drama/prompts/part1.txt -o my-drama/prompts/seedaudio-part1.txt
python3 scripts/script_builder.py lint-seedaudio my-drama/prompts/seedaudio-part1.txt
```

Read [references/seedaudio-prompting.md](./references/seedaudio-prompting.md) before authoring scripts. Keep each SeedAudio 1.5 request **<= 1400 characters** and natural Chinese pacing around **6–8 chars per 3s** (or split long chapters into multiple parts and concatenate cleanly).

### Step 3: Generate Audio — Priority Route A (ListenHub SeedAudio 1.5 API)

Always prefer `scripts/listenhub_voice.py` (calls `POST /v1/listenhub-voice/generate` with `model: "listenhub-voice-1.5"`). Estimate credits before generating:

```bash
# 1. Inspect available built-in voices (optional)
python3 scripts/listenhub_voice.py voices --keyword 评书

# 2. Estimate credits (30 credits/min for create mode)
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --mode create --duration 60

# 3. Generate single-pass audio drama (up to 360s, up to 6 voices)
python3 scripts/listenhub_voice.py generate \
  --text-file my-drama/prompts/seedaudio-part1.txt \
  --duration-hint 60 \
  --format mp3 \
  --out my-drama/audio/master.mp3
```

Multi-voice casting with references (prefix lines in script with `@音频1`, `@音频2`, ...):

```bash
python3 scripts/listenhub_voice.py generate \
  --text-file my-drama/prompts/seedaudio-part1.txt \
  --voice "speaker:<voice_id_1>" \
  --voice "reference:https://public-url/voice2.mp3" \
  --out my-drama/audio/master.mp3
```

If a task fails with `retryableOutput: true`, recover already-generated files for free instead of re-generating:

```bash
python3 scripts/listenhub_voice.py retry <taskId> --out my-drama/audio/master.mp3
```

SeedAudio 1.5 also supports `reference-video`, `dubbing` (30 languages), and `separate` (up to 6 stems). See [references/listenhub-api.md](./references/listenhub-api.md) for all endpoints and error codes (`33001`–`33026`).

**Fallback Route B (Only when SeedAudio 1.5 is unavailable or line-by-line synthetic timing is explicitly desired):**
Generate individual voice clips and mix with BGM sidechain ducking via `scripts/mix_audio.py`.

### Step 4: Align Script to Audio (Zero-Whisper Cloud ASR Supported)

On-screen subtitles and cue cards always come from the verbatim script file, never raw ASR text. Run three-tier alignment:

1. **Tier 1 (Recommended — no local Whisper needed):** Run ListenHub Cloud ASR to get millisecond word timestamps, then align:
   ```bash
   python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 \
     --terms 角色名 地名 \
     --out my-drama/tools/transcript.json

   python3 scripts/align_audio.py \
     --audio my-drama/audio/master.mp3 \
     --script my-drama/prompts/part1.txt \
     --drama my-drama/drama.json \
     --listenhub-transcript my-drama/tools/transcript.json \
     --output my-drama/tools/timing.json \
     --report my-drama/timing-report.md
   ```
2. **Tier 2:** Pass `--whisper-model /path/to/ggml-model.bin` if `whisper-cli` is installed locally.
3. **Tier 3:** Omit both flags to use built-in zero-dependency 50ms RMS envelope DP alignment. Use `--envelope-around SEC` to pinpoint wordless foley peaks (thunder, footsteps, slams).

### Step 5: Generate Layered Stills & Prep Cutouts

Use the same `LISTENHUB_API_KEY` with `scripts/listenhub_image.py` (`seedream-5-5` by default, 1K/2K, up to 10 local/URL reference images):

```bash
# Character sheet first (1:1, clean white background)
python3 scripts/listenhub_image.py generate \
  --prompt "<style_lock>, character turnaround sheet, pure white background, no text" \
  --ratio 1:1 --size 2K \
  --out my-drama/raw/sheet-hero.png

# Consistent pose using local sheet as reference (auto-encoded inlineData)
python3 scripts/listenhub_image.py generate \
  --prompt "<style_lock>, full body standing pose, pure white background, no text" \
  --ref my-drama/raw/sheet-hero.png \
  --ratio 3:4 --size 2K \
  --out my-drama/raw/pose-hero.png
```

Process cutouts (`unwhite` 4-edge floodfill, `trim`, `puppet` paper rim & drop shadow, `grade`) and inspect alpha transparency on a checkerboard:

```bash
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img
python3 scripts/prep_assets.py --preview my-drama/assets/img/pose-*.png --preview-out my-drama/review/alpha-check.png
```

Read [references/art-and-assets.md](./references/art-and-assets.md) for layering and prompt hygiene rules.

### Step 6: Choreograph Stage, Verify, & Render 1080p MP4

Register every custom scene on **`window.CUSTOM_SCENES[sceneId]`** with `{ init(host), render(t, localT) }` (pure functions of `t`, no frame-increment state). Read [references/stage-and-effects.md](./references/stage-and-effects.md) for the exact contract.

```bash
# Sync drama.json + timing.json + styles.json -> stage/drama-data.js
python3 scripts/init_project.py sync my-drama

# Snapshot key beats for visual QA
python3 scripts/render_video.py --project my-drama --snapshot-at 0,5,18,35 --snapshot-dir my-drama/review

# Assert forward/reverse determinism (max pixel diff <= 2/255)
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,25,45

# Render final 1080p30 MP4 (includes pre-render non-blank visual guard)
python3 scripts/render_video.py \
  --project my-drama \
  --audio my-drama/audio/master.mp3 \
  --output my-drama/output-1080p.mp4 \
  --fps 30 --fade-out 0.4
```

Before delivering, inspect Frame 0 and mid-video frames from the final MP4 and confirm `ffprobe` reports both H.264 video and AAC audio streams matching the expected duration.

## Bundled References

- [references/listenhub-api.md](./references/listenhub-api.md) — Complete ListenHub SeedAudio 1.5, Cloud ASR, and Seedream 5.5 OpenAPI reference, billing, and error codes.
- [references/seedaudio-prompting.md](./references/seedaudio-prompting.md) — Writing high-craft SeedAudio 1.5 timeline prompts (1400-char limit, pacing, SFX, multi-voice tags).
- [references/art-and-assets.md](./references/art-and-assets.md) — Layered still design, character-sheet consistency, and cutout/puppet prep.
- [references/stage-and-effects.md](./references/stage-and-effects.md) — Pure-`t` choreography cookbook, `window.CUSTOM_SCENES` contract, and pre-render visual guard.
- [references/styles.md](./references/styles.md) — Seven built-in visual theater presets.
