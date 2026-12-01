# ListenHub Audio Drama

[中文文档](./README.md)

Turn a novel chapter, history story, or dialogue script into a complete **1080p illustrated motion-comic / audio-drama video** — with multi-character acting, room ambience, foley SFX, background music, synced subtitles, and layered camera motion.

Instead of burning credits on frame-by-frame video generation, it splits sound and picture cleanly: **ListenHub SeedAudio 1.5** produces the entire audio drama in one continuous pass (voices, acting, SFX, and music), **Seedream 5.5** creates a handful of consistent layered stills and character cutouts, and a local deterministic stage engine animates cameras, breathing, particles, close-up inserts, and subtitles straight into 1080p MP4. You get consistent faces, crisp typography, and frame-exact timing at a fraction of video-model cost.

## Demo — *Those Things in the Ming Dynasty* (72s · 1080p30)

[![Ming Dynasty Ink-Shadow Audio Drama Demo](./docs/demo-ming-preview.jpg)](https://x.com/oran_ge/status/2127752200642560069)

Click the cover above to watch the full ink-shadow episode: [Watch on X](https://x.com/oran_ge/status/2127752200642560069)

## Three Ways to Run

Pick whichever matches your setup:

1. **With a ListenHub API Key (Recommended)**  
   Uses ListenHub SeedAudio 1.5 for single-pass audio drama (up to 6 minutes, up to 6 reference voices), ListenHub Cloud word-level ASR for subtitle timing, and Seedream 5.5 for consistent layered art — all with one key.
2. **Inside Cola or Another Agent With Built-In Voice & Image Tools (No API Key Needed)**  
   Generate per-line voice clips, instrumental BGM, and layered stills with your host agent's built-in tools, then run the exact same local mixing, cutout prep, and stage rendering pipeline.
3. **Bring Your Own Audio & Stills**  
   Drop in an existing audio file (for example, exported from ListenHub web) and images; built-in RMS envelope alignment needs zero extra installs.

## What's Inside

- **7 Built-In Theater Art Styles**: `copperplate` (default), `ink-shadow`, `papercut`, `storybook-cel`, `noir-manga`, `woodcut`, and `oil-storybook` — each with locked art prompts, color palettes, caption themes, and paper-puppet rim/shadow presets.
- **No Hand-Coded Animation Required (Works Great on Fast Models Too)**: Camera pushes/pans/shakes, multi-character staging with automatic ground shadows and elastic pose swaps, 6 deterministic particle presets (`leaves`, `snow`, `embers`, `rain`, `locusts`, `dust`), fullscreen or framed-card close-ups, and beat flashes all live cleanly in `drama.json`. Fast models like DeepSeek Flash can ship polished episodes without writing JavaScript, while custom JS scenes remain available when you want bespoke visuals.
- **Built-In Safety Nets**: Verbatim script verification, SeedAudio 1.5 length & pacing linting, automatic 1–2 line caption splitting, and pre-render visual checks that catch unmounted scenes, blank frames, or broken image paths before encoding.
- **Portable & Zero External HTTP Dependencies**: Works with Cola, Claude Code, Codex, Cursor, or any Agent Skills client.

## Setup

### 1. Install Local Dependencies

Requires Python 3.9+, `ffmpeg` / `ffprobe`, and Chrome or Chromium:

```bash
git clone https://github.com/marswaveai/listenhub-audio-drama.git
cd listenhub-audio-drama
pip install Pillow numpy
```

Place or symlink the folder into your agent's skills directory.

### 2. Configure ListenHub API Key (Optional)

This repository contains zero hardcoded credentials. To enable ListenHub SeedAudio 1.5 API calls:

1. Sign in to your personal [ListenHub](https://listenhub.ai/) account and create a key on the **API Keys** settings page.
2. Export it in your shell (never commit keys to git):

```bash
export LISTENHUB_API_KEY="lh_sk_your_personal_key_here"
```

The scripts also detect `~/.config/listenhub/openapi.json` automatically. Verify your setup with:

```bash
python3 scripts/check_env.py
```

## Quick Start

A complete 30-second ink-shadow template is ready to copy in [`examples/starter-ink-shadow/`](./examples/starter-ink-shadow/):

```bash
# 1. Initialize a project
python3 scripts/init_project.py init my-drama --title "Episode 1" --style ink-shadow

# 2. Lint SeedAudio 1.5 script
python3 scripts/script_builder.py lint-seedaudio examples/starter-ink-shadow/prompts/seedaudio-part1.txt

# 3. Generate single-pass audio with SeedAudio 1.5 + align captions via Cloud ASR
python3 scripts/listenhub_voice.py estimate --model listenhub-voice-1.5 --duration 32
python3 scripts/listenhub_voice.py generate --text-file my-drama/prompts/seedaudio-part1.txt --duration-hint 32 --out my-drama/audio/master.mp3
python3 scripts/listenhub_voice.py transcribe my-drama/audio/master.mp3 --out my-drama/tools/transcript.json
python3 scripts/align_audio.py --audio my-drama/audio/master.mp3 --script my-drama/prompts/part1.txt --listenhub-transcript my-drama/tools/transcript.json --output my-drama/tools/timing.json

# 4. Prep cutouts, sync drama.json, audit placement, preview live, get a yes, then render
python3 scripts/prep_assets.py my-drama/tools/prep.json --out-dir my-drama/assets/img
python3 scripts/init_project.py sync my-drama

# Scale comes from the plate: measure a door / bed / tent pole with a known real height
python3 scripts/stage_audit.py measure --plate my-drama/assets/img/bg_room.png --landmark 640,300,880,1010 --object-height 2.1
python3 scripts/stage_audit.py audit --project my-drama

# Real-time preview: the whole film plays in a normal browser, so slow machines don't wait
python3 scripts/preview_stage.py --project my-drama
# Clean recording surface: no control bar, click / Space to play, arrow keys to step
python3 scripts/preview_stage.py --project my-drama --hud off

# Nothing renders until the user has watched it and said yes
python3 scripts/preview_stage.py --project my-drama --approve

python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,20
python3 scripts/render_video.py --project my-drama --audio my-drama/audio/master.mp3 --output my-drama/output-1080p.mp4
```

`render_video.py` refuses to encode without that approval, and refuses again if `drama.json`, `timing.json` or the synced stage data changed afterwards — a sign-off only covers the film that was actually watched.

Rendering fans out across parallel workers (half the CPU cores by default, each with its own headless Chrome and encoder) and concatenates the slices losslessly — roughly five times faster than a single process. Force `--workers 1` to render serially.

The finished cut carries subtitles only. Role chips, director notes, SFX cue labels and setting cards are off unless a project opts in via `showRoleChip` / `showDirection` / `showCues` / `showCards` in `drama.json`.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](./LICENSE).
