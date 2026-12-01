#!/usr/bin/env python3
"""Environment & credential checker for listenhub-audio-drama skill."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from listenhub_client import get_base_url, mask_key, resolve_api_key


def find_chrome() -> str | None:
    candidates = [
        os.environ.get("CHROME_BIN", ""),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def check_python_pkg(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False


def check_cjk_fonts() -> list[str]:
    found: list[str] = []
    if platform.system() == "Darwin":
        font_dirs = [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library/Fonts",
        ]
        patterns = ["Songti", "Hiragino Sans GB", "PingFang", "STSong", "NotoSerifCJK", "NotoSansCJK"]
        for d in font_dirs:
            if not d.exists():
                continue
            for p in d.rglob("*"):
                if p.is_file():
                    for pat in patterns:
                        if pat.lower() in p.name.lower() and pat not in found:
                            found.append(pat)
    elif shutil.which("fc-list"):
        try:
            out = subprocess.check_output(["fc-list", ":lang=zh", "family"], text=True, timeout=5)
            seen = []
            for line in out.splitlines():
                fam = line.split(",")[0].strip()
                if fam and fam not in seen:
                    seen.append(fam)
            found = seen[:8]
        except Exception:
            pass
    return found


def run_check() -> dict:
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    api_key, key_src = resolve_api_key()

    required = {
        "python3": {"ok": sys.version_info >= (3, 9), "detail": py_ver},
        "pillow": {"ok": check_python_pkg("PIL"), "detail": "PIL" if check_python_pkg("PIL") else "missing (pip install Pillow)"},
        "numpy": {"ok": check_python_pkg("numpy"), "detail": "numpy" if check_python_pkg("numpy") else "missing (pip install numpy)"},
        "ffmpeg": {"ok": bool(shutil.which("ffmpeg")), "detail": shutil.which("ffmpeg") or "missing"},
        "ffprobe": {"ok": bool(shutil.which("ffprobe")), "detail": shutil.which("ffprobe") or "missing"},
        "chrome": {"ok": bool(find_chrome()), "detail": find_chrome() or "missing (install Google Chrome or set CHROME_BIN)"},
    }
    listenhub = {
        "api_key": {
            "ok": bool(api_key),
            "source": key_src or "unset",
            "masked": mask_key(api_key),
            "detail": (
                f"configured ({mask_key(api_key)} via {key_src})"
                if api_key
                else "not set — get your key from your ListenHub account API Keys page and export LISTENHUB_API_KEY"
            ),
        },
        "api_base": get_base_url(),
        "listenhub_cli": {
            "ok": bool(shutil.which("listenhub")),
            "detail": shutil.which("listenhub") or "not installed (optional — bundled Python scripts call OpenAPI directly)",
        },
    }
    optional = {
        "whisper-cli": {"ok": bool(shutil.which("whisper-cli")), "detail": shutil.which("whisper-cli") or "not installed (optional; ListenHub cloud ASR & RMS fallback built in)"},
        "faster_whisper": {"ok": check_python_pkg("faster_whisper"), "detail": "installed" if check_python_pkg("faster_whisper") else "not installed (optional)"},
        "node": {"ok": bool(shutil.which("node")), "detail": shutil.which("node") or "not installed (optional)"},
    }
    fonts = check_cjk_fonts()
    all_required_ok = all(item["ok"] for item in required.values())
    recommended_route = (
        "route_1_listenhub_seedaudio_api"
        if (all_required_ok and bool(api_key))
        else ("route_2_host_builtin_or_byo_media" if all_required_ok else "missing_local_deps")
    )
    return {
        "ok": all_required_ok,
        "ready_for_listenhub_api": all_required_ok and bool(api_key),
        "recommended_route": recommended_route,
        "platform": platform.platform(),
        "required": required,
        "listenhub": listenhub,
        "optional": optional,
        "cjk_fonts": fonts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check local dependencies and ListenHub API key status.")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    args = parser.parse_args()
    report = run_check()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Platform: {report['platform']}")
        print("\n[Required Local Tools]")
        for k, v in report["required"].items():
            mark = "OK" if v["ok"] else "MISSING"
            print(f"  {mark:7s} {k:12s} - {v['detail']}")
        print("\n[ListenHub SeedAudio 1.5 API]")
        lh = report["listenhub"]
        mark = "OK" if lh["api_key"]["ok"] else "UNSET"
        print(f"  {mark:7s} {'api_key':12s} - {lh['api_key']['detail']}")
        print(f"  {'INFO':7s} {'api_base':12s} - {lh['api_base']}")
        print("\n[Optional]")
        for k, v in report["optional"].items():
            mark = "OK" if v["ok"] else "SKIP"
            print(f"  {mark:7s} {k:15s} - {v['detail']}")
        print(f"\n[CJK Fonts] {', '.join(report['cjk_fonts']) if report['cjk_fonts'] else 'none detected'}")
        if report["ready_for_listenhub_api"]:
            status = "READY — Route 1 (ListenHub SeedAudio 1.5 API + Seedream 5.5 + Local Render)"
        elif report["ok"]:
            status = "LOCAL READY — Route 2 (use host built-in TTS/music/image tools or BYO media, or export LISTENHUB_API_KEY for SeedAudio 1.5)"
        else:
            status = "MISSING REQUIRED LOCAL DEPENDENCIES"
        print(f"\nOverall: {status}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
