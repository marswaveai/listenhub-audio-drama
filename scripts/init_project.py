#!/usr/bin/env python3
"""
Project scaffolding & data bundler for cola-audio-drama.

Subcommands:
  init : Initialize a clean project directory with stage/index.html, stage-engine.js, drama.json, scenes.js
  sync : Compile drama.json + tools/timing.json + assets/img/manifest.json + style preset into stage/drama-data.js
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
STYLES_PATH = SKILL_ROOT / "assets" / "styles.json"
ENGINE_PATH = SKILL_ROOT / "assets" / "stage-engine.js"
TEMPLATE_PATH = SKILL_ROOT / "assets" / "stage-template.html"


def load_styles() -> dict:
    return json.loads(STYLES_PATH.read_text(encoding="utf-8"))


def init_project(
    project_dir: Path,
    title: str,
    subtitle: str,
    style_key: str,
    audio_path: Path | None,
    script_path: Path | None,
) -> dict:
    styles = load_styles()
    if style_key not in styles:
        raise ValueError(f"Unknown style {style_key!r}. Available: {list(styles.keys())}")

    for rel in ("audio", "prompts", "raw", "assets/img", "tools", "stage", "review"):
        (project_dir / rel).mkdir(parents=True, exist_ok=True)

    # Copy engine & stage HTML
    shutil.copy2(ENGINE_PATH, project_dir / "stage" / "stage-engine.js")
    html = TEMPLATE_PATH.read_text(encoding="utf-8").replace("{{TITLE}}", title)
    (project_dir / "stage" / "index.html").write_text(html, encoding="utf-8")

    audio_rel = ""
    if audio_path and audio_path.exists():
        dst_audio = project_dir / "audio" / audio_path.name
        if audio_path.resolve() != dst_audio.resolve():
            shutil.copy2(audio_path, dst_audio)
        audio_rel = f"../audio/{audio_path.name}"

    if script_path and script_path.exists():
        dst_script = project_dir / "prompts" / script_path.name
        if script_path.resolve() != dst_script.resolve():
            shutil.copy2(script_path, dst_script)

    drama_json = {
        "title": title,
        "subtitle": subtitle,
        "style": style_key,
        "fps": 30,
        "coverHold": 0.55,
        "coverImage": "",
        "audioSrc": audio_rel,
        "anchors": [],
        "scenes": [
            {
                "id": "scene-01",
                "title": "第一场",
                "start": 0.0,
                "end": 10.0,
                "bgColor": styles[style_key]["palette"]["stage_bg"],
                "background": "",
                "layers": [],
                "poses": [],
                "inserts": [],
                "mist": True,
            }
        ],
    }
    (project_dir / "drama.json").write_text(json.dumps(drama_json, ensure_ascii=False, indent=2), encoding="utf-8")

    scenes_js = (
        "// Optional custom deterministic scene builders keyed by sceneDef.id.\n"
        "// Each builder provides { init(host, ctx), render(t, localT, host) }.\n"
        "// Scenes without a custom builder automatically use the declarative renderer in stage-engine.js.\n"
        "window.CUSTOM_SCENES = window.CUSTOM_SCENES || {};\n"
    )
    (project_dir / "stage" / "scenes.js").write_text(scenes_js, encoding="utf-8")

    sync_project(project_dir)
    return {
        "project": str(project_dir.resolve()),
        "style": style_key,
        "stage_html": str((project_dir / "stage" / "index.html").resolve()),
    }


def sync_project(project_dir: Path) -> dict:
    styles = load_styles()
    drama_path = project_dir / "drama.json"
    if not drama_path.exists():
        raise FileNotFoundError(f"drama.json not found in {project_dir}")

    # Refresh the stage engine from the skill assets. It is library code, never edited per
    # project, so syncing keeps every project on the same renderer as the skill.
    engine_updated = False
    engine_dst = project_dir / "stage" / "stage-engine.js"
    if ENGINE_PATH.exists():
        new_engine = ENGINE_PATH.read_text(encoding="utf-8")
        old_engine = engine_dst.read_text(encoding="utf-8") if engine_dst.exists() else ""
        if new_engine != old_engine:
            engine_dst.parent.mkdir(parents=True, exist_ok=True)
            engine_dst.write_text(new_engine, encoding="utf-8")
            engine_updated = True
    drama = json.loads(drama_path.read_text(encoding="utf-8"))
    style_key = drama.get("style", "copperplate")
    style = styles.get(style_key, styles["copperplate"])

    timing_path = project_dir / "tools" / "timing.json"
    timing = (
        json.loads(timing_path.read_text(encoding="utf-8"))
        if timing_path.exists()
        else {"duration": drama.get("duration", 10.0), "lines": [], "cues": [], "cards": [], "anchors": {}}
    )

    manifest_path = project_dir / "assets" / "img" / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {"style": style_key, "images": {}}
    )

    bundle = {
        "drama": drama,
        "timing": timing,
        "manifest": manifest,
        "style": style,
    }
    out_js = project_dir / "stage" / "drama-data.js"
    out_js.write_text(
        "window.DRAMA_DATA = " + json.dumps(bundle, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
    )
    return {"synced": str(out_js.resolve()), "engine_updated": engine_updated}


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize and sync a cola-audio-drama video project.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize a new project workspace.")
    p_init.add_argument("project_dir", type=Path)
    p_init.add_argument("--title", default="广播漫剧")
    p_init.add_argument("--subtitle", default="COLA × LISTENHUB")
    p_init.add_argument("--style", default="copperplate")
    p_init.add_argument("--audio", type=Path, default=None)
    p_init.add_argument("--script", type=Path, default=None)

    p_sync = sub.add_parser("sync", help="Rebuild stage/drama-data.js from drama.json, timing.json, manifest.json.")
    p_sync.add_argument("project_dir", type=Path, default=Path("."), nargs="?")

    args = parser.parse_args()
    if args.cmd == "init":
        res = init_project(args.project_dir, args.title, args.subtitle, args.style, args.audio, args.script)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "sync":
        result = sync_project(args.project_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
