# ListenHub Audio Drama Skill (`listenhub-audio-drama`)

[中文文档](./README.md)

An open-source Agent Skill that **prioritizes the ListenHub SeedAudio 1.5 (`listenhub-voice-1.5`) OpenAPI** to turn novels, stories, or drama scripts into **1080p illustrated motion-comic / audio-drama videos** — combining single-pass AI voice acting & soundscape, **ListenHub Seedream 5.5** layered stills, **ListenHub Cloud ASR** alignment, and deterministic HTML/JS puppet animation rendered locally via Chrome CDP + FFmpeg.

## Highlights

- **SeedAudio 1.5 First (`listenhub-voice-1.5`)**: Direct OpenAPI client (`scripts/listenhub_voice.py`) supporting up to **360s** single-pass multi-voice drama with ambience, foley SFX, and BGM, up to **6 reference voices**, plus `reference_video`, 30-language `dubbing`, stem `separate`, credit estimation, and free `/retry` recovery.
- **One API Key for Voice, ASR, & Art**:
  - `scripts/listenhub_voice.py transcribe`: Cloud word-level ASR (`/v1/audio-transcriptions`) for exact subtitle timing even without local Whisper.
  - `scripts/listenhub_image.py`: Default `seedream-5-5` layered stills with automatic local reference image encoding (`inlineData`, up to 10 refs) for consistent characters.
- **7 Theater Art Presets**: `copperplate` (default), `ink-shadow`, `papercut`, `storybook-cel`, `noir-manga`, `woodcut`, `oil-storybook`.
- **Deterministic Rendering + Anti-Black-Frame Guard**: Pure time-function `render(t)` engine, forward/reverse pixel-diff determinism check (`<= 2/255`), and automatic pre-render verification that catches unmounted scenes or blank frames before encoding.
- **Portable & Zero External HTTP Dependencies**: Uses Python 3 standard library for all API requests; works with Claude Code, Codex, Cola, Cursor, or standalone CLI workflows.

## API Key Setup (Bring Your Own ListenHub Key)

This repository contains **zero hardcoded credentials**. Get your own API key from your personal **ListenHub account** (`https://listenhub.ai` → Account Settings → **API Keys**, starting with `lh_sk_...`):

```bash
export LISTENHUB_API_KEY="lh_sk_your_personal_key_here"
```

The client also reads `~/.config/listenhub/openapi.json` (written by `listenhub openapi config set-key`). Verify setup safely (key is masked in output):

```bash
python3 scripts/check_env.py
```

## Local Requirements

- Python 3.9+ with `Pillow` and `numpy` (`pip install Pillow numpy`)
- `ffmpeg` and `ffprobe`
- Google Chrome or Chromium

## Quick Start

```bash
# 1. Initialize project
python3 scripts/init_project.py init my-drama --title "Episode 1" --style copperplate

# 2. Lint SeedAudio 1.5 prompt (1400-char limit, pacing, timeline continuity)
python3 scripts/script_builder.py lint-seedaudio my-drama/prompts/seedaudio-part1.txt

# 3. Estimate credits & generate single-pass audio via SeedAudio 1.5
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --duration 60
python3 scripts/listenhub_voice.py generate \
  --text-file my-drama/prompts/seedaudio-part1.txt \
  --duration-hint 60 \
  --out my-drama/audio/master.mp3

# 4. Align verbatim script via ListenHub Cloud ASR (or fallback to whisper/RMS)
python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 --out my-drama/tools/transcript.json
python3 scripts/align_audio.py \
  --audio my-drama/audio/master.mp3 \
  --script my-drama/prompts/part1.txt \
  --listenhub-transcript my-drama/tools/transcript.json \
  --output my-drama/tools/timing.json

# 5. Generate consistent stills with Seedream 5.5 + prep paper-puppet cutouts
python3 scripts/listenhub_image.py generate \
  --prompt "<style_lock>, character turnaround sheet, pure white background, no text" \
  --ratio 1:1 --size 2K --out my-drama/raw/sheet-hero.png
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img

# 6. Sync, verify determinism, and render 1080p30 MP4
python3 scripts/init_project.py sync my-drama
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,25
python3 scripts/render_video.py --project my-drama --audio my-drama/audio/master.mp3 --output my-drama/output-1080p.mp4
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](./LICENSE).
