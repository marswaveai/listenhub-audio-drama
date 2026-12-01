# ListenHub Audio Drama Skill (`listenhub-audio-drama`)

[中文文档](./README.md)

An open-source Agent Skill (v2.0) that turns novels, history stories, or scripts into **1080p illustrated motion-comic / audio-drama videos**. It **prioritizes the ListenHub SeedAudio 1.5 (`listenhub-voice-1.5`) OpenAPI** when `LISTENHUB_API_KEY` is set, seamlessly falls back to **host built-in TTS / music / image tools** (such as Cola's native media tools) when no API key is configured, and drives visuals with a **zero-JS cinema-grade declarative stage engine** rendered locally via Chrome CDP + FFmpeg.

---

## Featured Demo — *Those Things in the Ming Dynasty* (Ink-Shadow · 72s 1080p30)

[![Ming Dynasty Ink-Shadow Audio Drama Demo — Click to watch on X](./docs/demo-ming-preview.jpg)](https://x.com/oran_ge/status/2127752200642560069)

> Click the cover above to watch the full video on X: [Watch *Ming Dynasty* Demo on X](https://x.com/oran_ge/status/2127752200642560069)  
> *(Note: GitHub Markdown strips external `<iframe>` embeds. Once pushed to GitHub, you can also drag-and-drop an MP4 into the GitHub editor to use a native inline `<video>` player.)*

---

## Highlights (v2.0)

- **Smart 3-Tier Media Routing**:
  1. **Route 1 (Preferred — `LISTENHUB_API_KEY`)**: ListenHub SeedAudio 1.5 (`listenhub-voice-1.5`, up to 360s, up to 6 voices, acting + SFX + BGM in one take), ListenHub Cloud word-level ASR, and Seedream 5.5 layered stills.
  2. **Route 2 (Zero-Key Host Built-In)**: No API key? If your agent host provides built-in TTS, music, and image generation (e.g. Cola), produce per-line clips + BGM + stills directly and feed them into `scripts/mix_audio.py` and `scripts/prep_assets.py`.
  3. **Route 3 (BYO Media)**: Drop in any existing audio file and stills; built-in 50ms RMS envelope alignment needs zero extra installs.
- **Declarative Cinema Engine — Works Great Even on Fast Models (e.g. DeepSeek Flash)**:
  - `drama.json` declaratively supports `camera` (`push-in`/`pull-out`/`pan-left`/`pan-right`/`shakes`), multi-character `actors` with automatic soft ground shadows & elastic pose swaps, **6 built-in pure-time particle presets** (`leaves`, `snow`, `embers`, `rain`, `locusts`, `dust`), fullscreen/card `inserts`, and beat `flashes`.
  - **Zero custom JavaScript required for 90% of episodes.** Flagship models can still register optional `window.CUSTOM_SCENES[sceneId]` for bespoke visuals.
- **Automatic Caption Splitting & Pre-Render Visual Guards**:
  - Auto-splits long sentences into crisp 1–2 line captions (`--max-caption-chars 24`).
  - `render_video.py` verifies mounted DOM nodes, non-blank luma/variance, zero broken images (`naturalWidth > 0`), and caption line count before encoding.
- **Golden 30s Starter Example Included**: Copy [`examples/starter-ink-shadow/`](./examples/starter-ink-shadow/) to ship on the first run.

---

## API Key Setup (Optional for Host Built-In Users)

This repository contains **zero hardcoded credentials**.

- **For Route 1 (SeedAudio 1.5 OpenAPI)**: Get a personal key from your **ListenHub account** (`https://listenhub.ai` → Settings → **API Keys**, `lh_sk_...`) and export it locally:
  ```bash
  export LISTENHUB_API_KEY="lh_sk_your_personal_key_here"
  ```
  Also reads `~/.config/listenhub/openapi.json` automatically.
- **For Route 2 (Cola / Built-In Host Media Tools)**: No API key needed — run `python3 scripts/check_env.py` and let your agent use built-in TTS/music/image tools with `scripts/mix_audio.py`.

---

## Quick Start

```bash
git clone https://github.com/marswaveai/listenhub-audio-drama.git
cd listenhub-audio-drama
pip install Pillow numpy
python3 scripts/check_env.py

# 1. Initialize project
python3 scripts/init_project.py init my-drama --title "Episode 1" --style ink-shadow

# 2. Lint SeedAudio 1.5 prompt
python3 scripts/script_builder.py lint-seedaudio examples/starter-ink-shadow/prompts/seedaudio-part1.txt

# 3. Generate audio (Route 1: SeedAudio 1.5 API + Cloud ASR)
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --duration 32
python3 scripts/listenhub_voice.py generate --text-file my-drama/prompts/seedaudio-part1.txt --duration-hint 32 --out my-drama/audio/master.mp3
python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 --out my-drama/tools/transcript.json
python3 scripts/align_audio.py --audio my-drama/audio/master.mp3 --script my-drama/prompts/part1.txt --listenhub-transcript my-drama/tools/transcript.json --output my-drama/tools/timing.json

# 4. Prep cutouts, sync declarative drama.json, verify determinism, and render 1080p30 MP4
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img
python3 scripts/init_project.py sync my-drama
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,20
python3 scripts/render_video.py --project my-drama --audio my-drama/audio/master.mp3 --output my-drama/output-1080p.mp4
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](./LICENSE).
