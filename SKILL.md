---
name: listenhub-audio-drama
description: "Turn a novel chapter, story text, or script into a 1080p illustrated motion-comic / audio-drama video. Prioritizes the ListenHub SeedAudio 1.5 OpenAPI (`listenhub-voice-1.5`) when `LISTENHUB_API_KEY` is configured, and seamlessly falls back to host built-in TTS/music/image tools (such as Cola's native media capabilities) or user-provided media when no API key is set. Uses a cinema-grade declarative JSON stage engine (camera moves, shakes, multi-actor ground shadows, 6 deterministic particle presets, fullscreen/card inserts) so fast models like DeepSeek Flash produce polished 1080p videos without writing custom JavaScript. Use when the user asks to turn a novel or story into an audio drama or motion comic video, generate SeedAudio 1.5 audio via ListenHub API, illustrate a radio play, or says \"小说转广播剧\", \"一键直出广播漫剧\", \"用 ListenHub SeedAudio 做漫剧\", \"广播剧配画面\", \"听书配动画\", or \"audio drama video\"."
license: MIT
---

# ListenHub Audio Drama (SeedAudio 1.5 First, Zero-JS Declarative Stage)

Turn novels, history episodes, or drama scripts into polished **1080p motion-comic / audio-drama videos** at a fraction of video-model cost:

1. **Smart 3-Tier Media Routing** — Prioritize **ListenHub SeedAudio 1.5 (`listenhub-voice-1.5`) OpenAPI** when `LISTENHUB_API_KEY` is set; automatically use **host built-in TTS / BGM / image tools** (e.g. Cola native voice & image capabilities) when running without an API key; or accept **user-supplied audio & stills**.
2. **Cinema-Grade Declarative Stage (Zero Custom JS Needed)** — Fill structured fields in `drama.json` (`camera`, `actors` with automatic ground shadows & pose swaps, 6 built-in pure-time `particles`, fullscreen/card `inserts`, and `flashes`). Even lightweight models (e.g. DeepSeek Flash) can produce consistent, cinematic 1080p episodes on the first try without hand-coding JavaScript.
3. **Automatic Caption Splitting & Visual Pre-Render Guards** — Long lines auto-split cleanly into 1–2 line subtitles; `render_video.py` catches unmounted scenes, blank frames, broken images, and caption overflows before encoding.
4. **Live Browser Preview Before Rendering** — `preview_stage.py` serves the stage so the whole episode plays in real time in a normal browser (or gets screen-recorded) while a full 1080p render is still minutes away. The final cut carries subtitles only — no role chips, director notes, or cue labels.

Start from the bundled 30-second golden template in `examples/starter-ink-shadow/` whenever unsure about schema details.

## Delivery Contract (Not Optional)

A perfect render of a badly staged film is worthless, and rendering is the slowest, most expensive step. So the order is fixed:

1. **Audit placement** — `stage_audit.py audit`, then look at the gridded contact sheets.
2. **Preview in a browser** — `preview_stage.py`, show the film to the user at real time.
3. **Wait for a yes.** Not silence, not "looks fine" from yourself. The user.
4. **Approve** — `preview_stage.py --project <dir> --approve`.
5. **Only then render.** `render_video.py` refuses to encode without that approval, and refuses again if `drama.json`, `tools/timing.json` or `stage/drama-data.js` changed since — a stale client was watched for a film that is no longer this film.

The gates are there because staging mistakes pass every automatic check: oversized figures, feet in the air, furniture drawn twice, the same plate at two character sizes. They render cleanly and look broken, which costs a full re-render instead of a one-line fix.

## Step 0: Check Environment & Pick Media Route

```bash
python3 scripts/check_env.py
```

Required local tools: Python 3.9+, `Pillow`, `numpy`, `ffmpeg`/`ffprobe`, and Chrome/Chromium.

Choose the highest available route automatically (never hardcode or commit API keys):

| Route | When to Use | Audio & Music | Visual Stills |
| --- | --- | --- | --- |
| **Route 1 (Preferred)** | `LISTENHUB_API_KEY` is set (or `~/.config/listenhub/openapi.json` exists) | `scripts/listenhub_voice.py` (SeedAudio 1.5 single-pass up to 360s, up to 6 voices + SFX + BGM) | `scripts/listenhub_image.py` (`seedream-5-5` with local character-sheet refs) |
| **Route 2 (Zero-Key Host Built-In)** | No `LISTENHUB_API_KEY`, but your agent host provides built-in TTS, music, and image generation (e.g. Cola built-in media tools) | Generate per-line voice clips + instrumental BGM with host tools, then mix & sidechain-duck via `scripts/mix_audio.py` | Generate character sheet & reference-locked layered stills with host image tool |
| **Route 3 (BYO Media)** | User already provides an audio file (e.g. exported from ListenHub web) and/or images | Align directly via `scripts/align_audio.py` (RMS envelope fallback needs zero installs) | Use user stills + `scripts/prep_assets.py` |

To enable Route 1, tell the user to create a personal key in their **ListenHub account → API Keys** and export it:
```bash
export LISTENHUB_API_KEY="lh_sk_your_key_here"
```

## Step 1: Choose Style & Initialize Project

Pick one of the 7 built-in presets in `assets/styles.json` (default `copperplate`; see [references/styles.md](./references/styles.md)):
`copperplate` | `ink-shadow` | `papercut` | `storybook-cel` | `noir-manga` | `woodcut` | `oil-storybook`.

```bash
python3 scripts/init_project.py init my-drama \
  --title "Story Title" \
  --subtitle "Episode 1" \
  --style ink-shadow
```

## Step 2: Build & Lint Verbatim Script

Preserve source prose verbatim using `{{start~end}}` anchors so zero characters are paraphrased or skipped:

```bash
python3 scripts/script_builder.py fill source.txt my-drama/prompts/part1.tpl.txt --out-dir my-drama/prompts
python3 scripts/script_builder.py check source.txt my-drama/prompts/part1.txt
```

If using **Route 1 (SeedAudio 1.5)**, export and lint before calling the API (enforces 1400-char limit, timeline continuity, and 6–8 Chinese chars / 3s pacing; see [references/seedaudio-prompting.md](./references/seedaudio-prompting.md)):

```bash
python3 scripts/script_builder.py to-seedaudio my-drama/prompts/part1.txt -o my-drama/prompts/seedaudio-part1.txt
python3 scripts/script_builder.py lint-seedaudio my-drama/prompts/seedaudio-part1.txt
```

## Step 3: Produce Audio & Exact Timing

### Route 1 — ListenHub SeedAudio 1.5 API (Single-Pass Drama)

```bash
# Estimate credits (30 credits/min in create mode)
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --mode create --duration 60

# Generate continuous dialogue + acting + SFX + BGM (up to 360s, up to 6 --voice specs)
python3 scripts/listenhub_voice.py generate \
  --text-file my-drama/prompts/seedaudio-part1.txt \
  --duration-hint 60 \
  --format mp3 \
  --out my-drama/audio/master.mp3

# Cloud word-level ASR (no local Whisper needed) + auto-split captions (<=24 chars)
python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 \
  --terms 角色名 地名 --out my-drama/tools/transcript.json

python3 scripts/align_audio.py \
  --audio my-drama/audio/master.mp3 \
  --script my-drama/prompts/part1.txt \
  --drama my-drama/drama.json \
  --listenhub-transcript my-drama/tools/transcript.json \
  --max-caption-chars 24 \
  --output my-drama/tools/timing.json \
  --report my-drama/timing-report.md
```

If a voice task fails with `retryableOutput: true`, recover it free via `scripts/listenhub_voice.py retry <taskId> --out ...`. See [references/listenhub-api.md](./references/listenhub-api.md) for `reference_video`, 30-language `dubbing`, `separate`, and error codes `33001`–`33026`.

### Route 2 — Host Built-In TTS & Music (No ListenHub API Key Required)

Generate each speaker's lines and an instrumental BGM using your agent host's built-in TTS and music tools, write `my-drama/tools/mix_plan.json`, and run:

```bash
python3 scripts/mix_audio.py \
  --plan my-drama/tools/mix_plan.json \
  --output my-drama/audio/master.m4a \
  --timing my-drama/tools/timing.json \
  --max-caption-chars 24
```

`mix_audio.py` concatenates clips with custom pauses, sidechain-ducks BGM under speech, outputs exact line timestamps, and auto-splits long sentences into crisp 1–2 line captions.

### Route 3 — User-Provided Audio

Run `scripts/align_audio.py` omitting `--listenhub-transcript` (uses local `--whisper-model` if present, otherwise built-in zero-dependency 50ms RMS envelope alignment).

## Step 4: Generate Layered Stills & Prep Cutouts

Append the exact `prompt_lock_zh` / `prompt_lock_en` from `assets/styles.json` to every image prompt. Generate a clean **character turnaround sheet** first on pure white background, then pass it as a reference image for all poses, close-up inserts, and the Frame 0 cover.

- **Route 1 (`LISTENHUB_API_KEY`)**:
  ```bash
  python3 scripts/listenhub_image.py generate \
    --prompt "<style_lock>, character sheet, pure white background, no text" \
    --ratio 1:1 --size 2K --out my-drama/raw/sheet-hero.png
  python3 scripts/listenhub_image.py generate \
    --prompt "<style_lock>, full body standing pose, pure white background, no text" \
    --ref my-drama/raw/sheet-hero.png \
    --ratio 3:4 --size 2K --out my-drama/raw/pose-hero.png
  ```
- **Route 2 (Host built-in image tool)**: Generate the same assets (`raw/sheet-*.png`, `raw/bg-*.png`, `raw/pose-*.png`, `raw/ins-*.png`, `raw/cover.png`) using your host's image tool with reference-image consistency.

Cut out white backgrounds (`unwhite` 4-edge floodfill + enclosed-hole removal), add style-matched paper-puppet rims/shadows, and inspect alpha transparency:

```bash
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img
python3 scripts/prep_assets.py --preview my-drama/assets/img/pose-*.png --preview-out my-drama/review/alpha-check.png
```

## Step 5: Compose Declarative `drama.json` (Default — Zero Custom JS!)

Prefer declarative scenes in `my-drama/drama.json` over hand-writing `stage/scenes.js`. The built-in engine (`assets/stage-engine.js`) renders:
- `camera`: `{ "mode": "push-in"|"pull-out"|"pan-left"|"pan-right"|"static", "shakes": [{"at": 12.4, "duration": 0.45, "amp": 16}] }`
- `actors`: multi-character array with `slot: "left"|"center"|"right"`, automatic soft ground shadows (`groundShadow: true`), `motion: "breathe"|"walk"|"idle"`, and elastic `poses: [{"at": 0, "src": "..."}]`
- `particles`: built-in deterministic Canvas presets (`"leaves"`, `"snow"`, `"embers"`, `"rain"`, `"locusts"`, `"dust"`)
- `inserts`: `{ "start": 4.0, "end": 9.0, "src": "...", "mode": "card"|"fullscreen" }`
- `flashes`: `[{"at": 12.4, "duration": 0.25, "color": "#d94b38", "peakOpacity": 0.55}]`

Copy `examples/starter-ink-shadow/drama.json` as your starting point. Only write custom `window.CUSTOM_SCENES[sceneId]` JS (see [references/stage-and-effects.md](./references/stage-and-effects.md)) when you need bespoke geometric diagrams or split-screen effects beyond the declarative primitives.

## Step 6: Stage & Audit Placement (Before Preview or Render)

A stage can render perfectly and still look wrong, because the failure mode here is not a rendering bug: a figure twice the height of the door, feet hanging above the floor, a quilt pasted onto a plate that already draws a bed, or the same background reused at two character sizes. Every automated guard passes all of those.

**Scale comes from the plate, not from the thumbnail.** Measure a landmark whose real height you know and convert:

```bash
python3 scripts/stage_audit.py measure \
  --plate my-drama/assets/img/bg_room.png \
  --landmark 640,300,880,1010 --object-height 2.1 --human-height 1.72
# -> { "maxHeight": 582, "bottom": 70, "centerX": 760 }
```

Paste `maxHeight` / `bottom` / `x` into `drama.json`. `bottom` is measured from the frame edge to the **ground line under that spot**, so feet land on the floor rather than floating.

Then run the audit and actually look at what it renders:

```bash
python3 scripts/stage_audit.py audit --project my-drama
```

It fails on oversized actors, off-frame placement, missing ground contact, insert cards covering the actor they support, figures standing inside each other, and a shared plate used at two different scales — and writes gridded contact sheets to `my-drama/review/audit/sheet_*.png` for the proportion judgement no check can make. Read [references/staging.md](./references/staging.md) before placing actors in a new kind of set; it lists the four traps and the landmarks worth measuring.

## Step 7: Preview Live in the Browser (Do This Before Rendering)

Rendering thousands of 1080p frames through headless Chrome takes minutes on a slow machine. The stage itself plays in real time in a normal browser, and it is the exact same deterministic renderer, so the preview is what the MP4 will contain.

```bash
# Sync drama.json + timing.json + styles.json -> stage/drama-data.js (also refreshes stage-engine.js)
python3 scripts/init_project.py sync my-drama

# Serve the project and open it — watch it in real time, then judge the cut
python3 scripts/preview_stage.py --project my-drama

# Clean recording surface: no control bar, click / Space to play, ←/→ to step
python3 scripts/preview_stage.py --project my-drama --hud off --at 42
```

Use the preview to fix timing, framing, and caption breaks first — every fix is instant here and costs minutes in a render. If the user needs a file right now and the machine is slow, screen-record the HUD-less preview; come back for the encoded MP4 later.

The preview page carries a **scene strip** across the top (one chip per scene, click to jump), because reviewing shot by shot is what catches a figure in the wrong place. Scrub with `←/→` (Shift = 1 s). When the user has watched the whole film and said yes:

```bash
python3 scripts/preview_stage.py --project my-drama --approve --note "user reviewed: pacing + staging ok"
```

That writes `tools/preview-signoff.json` and unlocks the render. Never approve on the user's behalf.

## Step 8: Verify & Render 1080p MP4

`render_video.py` checks the preview sign-off first and exits with code 2 if it is missing or stale. `--skip-preview-gate` exists for CI and throwaway tests only; using it to ship a cut nobody watched defeats the point of the gate.

```bash
# Snapshot key beats for visual review (Frame 0 cover + mid-scenes)
python3 scripts/render_video.py --project my-drama --snapshot-at 0,5,18,35 --snapshot-dir my-drama/review

# Assert forward/reverse determinism (max pixel diff <= 2/255)
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,25,40

# Render final 1080p30 MP4 (runs automatic pre-render non-blank, DOM, broken-image, & caption checks)
python3 scripts/render_video.py \
  --project my-drama \
  --audio my-drama/audio/master.mp3 \
  --output my-drama/output-1080p.mp4 \
  --fps 30 --fade-out 0.4
```

Verify the final MP4 with `ffprobe` (both H.264 video and AAC audio streams present) and visually inspect at least Frame 0 and two mid-video snapshots before delivering. Check one frame for stray overlays: a finished cut shows the subtitle only.

## Bundled Resources

- `examples/starter-ink-shadow/` — Complete 30-second declarative golden template (script, `prep.json`, `drama.json`).
- [references/staging.md](./references/staging.md) — Scale, ground contact and the compositing traps that pass every automated guard but look wrong on screen.
- [references/listenhub-api.md](./references/listenhub-api.md) — ListenHub SeedAudio 1.5, Cloud ASR, and Seedream 5.5 OpenAPI reference & error codes.
- [references/seedaudio-prompting.md](./references/seedaudio-prompting.md) — High-craft SeedAudio 1.5 timeline prompt rules.
- [references/art-and-assets.md](./references/art-and-assets.md) — Layered still design, character sheets, and cutout/puppet prep.
- [references/stage-and-effects.md](./references/stage-and-effects.md) — Declarative `drama.json` schema + optional `CUSTOM_SCENES` cookbook.
- [references/styles.md](./references/styles.md) — Seven built-in visual theater presets.
