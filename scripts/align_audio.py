#!/usr/bin/env python3
"""
Audio-to-Script Aligner & RMS Envelope Inspector for cola-audio-drama.

Works in three progressive accuracy tiers:
  1. Whisper JSON / local whisper CLI (character/word-level timestamps refined by 50ms RMS envelope)
  2. Pure FFmpeg 50ms RMS Voice-Activity Detection + character-weighted DP mapping (zero extra installs)
  3. Envelope inspection (--envelope-around SEC) for pinpointing wordless foley/gasps/thuds.

All on-screen text is strictly taken from the script file, never from ASR output.
"""

from __future__ import annotations

import argparse
import array
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_builder import normalize_ws, parse_script_text, split_long_lines  # noqa: E402


def probe_duration(audio_path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ],
        text=True,
    ).strip()
    return float(out)


def compute_rms_envelope(audio_path: Path, frame_ms: int = 50) -> tuple[list[float], float]:
    """Compute dBFS RMS energy per 50ms frame using FFmpeg mono 16kHz PCM."""
    sr = 16000
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(audio_path),
        "-ac",
        "1",
        "-ar",
        str(sr),
        "-f",
        "s16le",
        "pipe:1",
    ]
    raw = subprocess.check_output(cmd)
    samples = array.array("h")
    samples.frombytes(raw)
    step = int(sr * frame_ms / 1000)
    db_frames: list[float] = []
    for i in range(0, len(samples), step):
        chunk = samples[i : i + step]
        if not chunk:
            continue
        mean_sq = sum(x * x for x in chunk) / len(chunk)
        rms = math.sqrt(mean_sq) / 32768.0
        db = 20.0 * math.log10(max(rms, 1e-6))
        db_frames.append(round(db, 2))
    duration = len(samples) / sr
    return db_frames, round(duration, 3)


def format_envelope_strip(db_frames: list[float], center_s: float, window_s: float = 4.0, frame_ms: int = 50) -> str:
    ramp = " .:-=+*#%@"
    step_s = frame_ms / 1000.0
    start_idx = max(0, int((center_s - window_s) / step_s))
    end_idx = min(len(db_frames), int((center_s + window_s) / step_s))
    lines = [f"RMS envelope around {center_s:.2f}s (step={frame_ms}ms):"]
    peak_db = -999.0
    peak_t = center_s
    for idx in range(start_idx, end_idx):
        t = idx * step_s
        db = db_frames[idx]
        if db > peak_db:
            peak_db = db
            peak_t = t
        level = max(0, min(len(ramp) - 1, int((db + 55.0) / 5.0)))
        bar = ramp[level] * max(1, level + 1)
        lines.append(f"  {t:6.2f}s | {db:6.1f} dB | {bar}")
    lines.append(f"Peak in window: {peak_t:.2f}s ({peak_db:.1f} dB)")
    return "\n".join(lines)


def detect_speech_islands(db_frames: list[float], frame_ms: int = 50) -> list[tuple[float, float]]:
    """Find active audio islands separated by pauses >= 250ms."""
    if not db_frames:
        return []
    sorted_db = sorted(db_frames)
    floor = sorted_db[int(len(sorted_db) * 0.15)]
    peak = sorted_db[int(len(sorted_db) * 0.95)]
    thresh = max(floor + 6.0, peak - 24.0)
    step_s = frame_ms / 1000.0

    active = [db >= thresh for db in db_frames]
    islands: list[tuple[int, int]] = []
    start = None
    for i, flag in enumerate(active):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            islands.append((start, i))
            start = None
    if start is not None:
        islands.append((start, len(active)))

    # Merge islands separated by < 250ms
    min_gap_frames = max(1, int(250 / frame_ms))
    merged: list[tuple[int, int]] = []
    for s, e in islands:
        if merged and (s - merged[-1][1]) < min_gap_frames:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))

    # Drop tiny blips < 100ms
    return [(round(s * step_s, 3), round(e * step_s, 3)) for s, e in merged if (e - s) >= 2]


def refine_span_with_rms(start_s: float, end_s: float, db_frames: list[float], frame_ms: int = 50) -> tuple[float, float]:
    """Trim leading/trailing silence inside a candidate line span using RMS envelope."""
    step_s = frame_ms / 1000.0
    i0 = max(0, int(start_s / step_s))
    i1 = min(len(db_frames), max(i0 + 1, int(math.ceil(end_s / step_s))))
    seg = db_frames[i0:i1]
    if not seg:
        return round(start_s, 3), round(end_s, 3)
    local_peak = max(seg)
    thresh = local_peak - 22.0
    first = next((k for k, v in enumerate(seg) if v >= thresh), 0)
    last = len(seg) - 1 - next((k for k, v in enumerate(reversed(seg)) if v >= thresh), 0)
    if last < first:
        return round(start_s, 3), round(end_s, 3)
    new_s = max(start_s, (i0 + first) * step_s)
    new_e = min(end_s, (i0 + last + 1) * step_s)
    if new_e - new_s < 0.15:
        return round(start_s, 3), round(end_s, 3)
    return round(new_s, 3), round(new_e, 3)


def parse_listenhub_transcript(raw: dict) -> list[dict]:
    """Convert ListenHub /v1/audio-transcriptions/{id}/transcript JSON into word/sentence tokens."""
    tokens: list[dict] = []
    sentences = raw.get("sentences") or (raw.get("data") or {}).get("sentences") or []
    for sent in sentences:
        words = sent.get("words") or []
        if words:
            for w in words:
                txt = str(w.get("text") or w.get("word") or "").strip()
                if not txt:
                    continue
                s_ms = w.get("startMs", w.get("beginTime", sent.get("startMs", 0)))
                e_ms = w.get("endMs", w.get("endTime", sent.get("endMs", s_ms)))
                tokens.append(
                    {
                        "text": txt,
                        "start": float(s_ms) / 1000.0,
                        "end": float(e_ms) / 1000.0,
                    }
                )
        else:
            txt = str(sent.get("text") or "").strip()
            if not txt:
                continue
            s_ms = sent.get("startMs", sent.get("beginTime", 0))
            e_ms = sent.get("endMs", sent.get("endTime", s_ms))
            tokens.append(
                {
                    "text": txt,
                    "start": float(s_ms) / 1000.0,
                    "end": float(e_ms) / 1000.0,
                }
            )
    return tokens


def try_run_whisper(audio_path: Path, model_path: Path | None) -> list[dict] | None:
    """Optional local whisper-cli transcription returning [{text, start, end}]."""
    cli = shutil.which("whisper-cli")
    if not cli or not model_path or not model_path.exists():
        return None
    with tempfile.TemporaryDirectory(prefix="cola_whisper_") as td:
        wav = Path(td) / "input.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(audio_path), "-ar", "16000", "-ac", "1", str(wav)],
            check=True,
        )
        out_prefix = Path(td) / "out"
        subprocess.run(
            [cli, "-m", str(model_path), "-f", str(wav), "-l", "zh", "-oj", "-of", str(out_prefix)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        json_file = Path(f"{out_prefix}.json")
        if not json_file.exists():
            return None
        raw = json.loads(json_file.read_text(encoding="utf-8"))
        tokens = []
        for seg in raw.get("transcription", []):
            off = seg.get("offsets", {})
            tokens.append(
                {
                    "text": seg.get("text", ""),
                    "start": off.get("from", 0) / 1000.0,
                    "end": off.get("to", 0) / 1000.0,
                }
            )
        return tokens


def align_lines_rms(lines: list[dict], islands: list[tuple[float, float]], duration: float, db_frames: list[float]) -> list[dict]:
    """Map script lines onto detected speech islands proportionally by spoken character weight."""
    if not lines:
        return []
    if not islands:
        islands = [(0.5, max(1.0, duration - 0.5))]

    total_speech_time = sum(max(0.05, e - s) for s, e in islands)
    weights = [max(2, ln.get("chars", 0)) for ln in lines]
    total_weight = sum(weights)

    # Flatten island time into cumulative timeline, then map back to wall clock
    def speech_pos_to_wall(pos: float) -> float:
        acc = 0.0
        for s, e in islands:
            span = max(0.05, e - s)
            if pos <= acc + span:
                return s + (pos - acc)
            acc += span
        return islands[-1][1]

    aligned = []
    acc_w = 0
    for ln, w in zip(lines, weights):
        p0 = total_speech_time * (acc_w / total_weight)
        p1 = total_speech_time * ((acc_w + w) / total_weight)
        acc_w += w
        raw_s = speech_pos_to_wall(p0)
        raw_e = speech_pos_to_wall(p1)
        ref_s, ref_e = refine_span_with_rms(raw_s, raw_e, db_frames)
        aligned.append(
            {
                "id": ln["id"],
                "index": ln["index"],
                "role": ln["role"],
                "direction": ln["direction"],
                "text": ln["text"],
                "start": ref_s,
                "end": max(round(ref_s + 0.2, 3), ref_e),
                "confidence": "rms_proportional",
            }
        )
    return aligned


PUNCT_RE = re.compile(r"[\s，。！？、；：“”\"'‘’（）()【】《》—…·,\.!?;:\-]+")


def _spoken_only(text: str) -> str:
    return PUNCT_RE.sub("", text or "")


def align_lines_whisper(lines: list[dict], tokens: list[dict], duration: float, db_frames: list[float]) -> list[dict]:
    """Align script lines against ASR word/segment tokens via punctuation-stripped character mapping."""
    char_timeline: list[tuple[str, float, float]] = []
    for tok in tokens:
        clean = _spoken_only(tok.get("text", ""))
        if not clean:
            continue
        ts = float(tok["start"])
        te = max(ts + 0.04, float(tok["end"]))
        step = (te - ts) / len(clean)
        for i, ch in enumerate(clean):
            char_timeline.append((ch, ts + i * step, ts + (i + 1) * step))

    if not char_timeline:
        return align_lines_rms(lines, detect_speech_islands(db_frames), duration, db_frames)

    total_asr_chars = len(char_timeline)
    script_weights = [max(1, len(_spoken_only(ln.get("text", "")))) for ln in lines]
    total_script_chars = sum(script_weights)

    aligned = []
    acc = 0
    for ln, w in zip(lines, script_weights):
        idx0 = min(total_asr_chars - 1, int(round(total_asr_chars * (acc / total_script_chars))))
        idx1 = min(total_asr_chars - 1, max(idx0, int(round(total_asr_chars * ((acc + w) / total_script_chars))) - 1))
        acc += w
        raw_s = char_timeline[idx0][1]
        raw_e = char_timeline[idx1][2]
        ref_s, ref_e = refine_span_with_rms(raw_s, raw_e, db_frames)
        aligned.append(
            {
                "id": ln["id"],
                "index": ln["index"],
                "role": ln["role"],
                "direction": ln["direction"],
                "text": ln["text"],
                "start": ref_s,
                "end": max(round(ref_s + 0.2, 3), ref_e),
                "confidence": "whisper_rms",
            }
        )
    return aligned


def place_cues(parsed_cues: list[dict], aligned_lines: list[dict], duration: float) -> list[dict]:
    placed = []
    for cue in parsed_cues:
        after_idx = cue.get("after_line", -1)
        hint = cue.get("timing_hint", "gap")
        if after_idx < 0 or not aligned_lines:
            s = 0.2
            e = min(duration, 2.4)
        else:
            prev_ln = aligned_lines[min(after_idx, len(aligned_lines) - 1)]
            next_ln = aligned_lines[after_idx + 1] if after_idx + 1 < len(aligned_lines) else None
            if hint == "sync_prev":
                s = prev_ln["start"]
                e = min(duration, max(s + 1.8, prev_ln["end"]))
            elif hint == "end_prev":
                s = max(prev_ln["start"], prev_ln["end"] - 0.5)
                e = min(duration, s + 2.2)
            else:
                s = prev_ln["end"]
                gap_end = next_ln["start"] if next_ln else duration
                e = min(duration, max(s + 1.8, gap_end))
        placed.append(
            {
                "id": cue["id"],
                "kind": cue["kind"],
                "text": cue["text"],
                "start": round(s, 3),
                "end": round(e, 3),
            }
        )
    return placed


def build_setting_cards(parsed: dict, aligned_lines: list[dict], duration: float) -> list[dict]:
    cards = []
    cursor = 2.0
    if parsed.get("ambience"):
        cards.append(
            {
                "id": "card-ambience",
                "title": "声场与环境设计",
                "body": " / ".join(parsed["ambience"][:2]),
                "start": round(cursor, 2),
                "end": round(min(duration, cursor + 5.0), 2),
            }
        )
        cursor += 6.0
    if parsed.get("music"):
        cards.append(
            {
                "id": "card-music",
                "title": "配乐设计",
                "body": " / ".join(parsed["music"][:2]),
                "start": round(cursor, 2),
                "end": round(min(duration, cursor + 5.0), 2),
            }
        )
        cursor += 6.0
    for idx, role_desc in enumerate(parsed.get("roles", [])[:4]):
        if cursor >= duration - 2.0:
            break
        cards.append(
            {
                "id": f"card-role-{idx}",
                "title": "角色音色设定",
                "body": role_desc,
                "start": round(cursor, 2),
                "end": round(min(duration, cursor + 4.5), 2),
            }
        )
        cursor += 6.5
    return cards


def resolve_anchors(anchor_specs: list[dict], aligned_lines: list[dict]) -> dict[str, float]:
    resolved: dict[str, float] = {}
    for spec in anchor_specs:
        key = spec["key"]
        line_idx = int(spec.get("line", 0))
        if line_idx < 0 or line_idx >= len(aligned_lines):
            continue
        ln = aligned_lines[line_idx]
        needle = spec.get("needle", "")
        edge = spec.get("edge", "start")
        if needle and needle in ln["text"] and len(ln["text"]) > 0:
            pos = ln["text"].find(needle)
            frac = (pos + (len(needle) if edge == "end" else 0)) / len(ln["text"])
            t = ln["start"] + (ln["end"] - ln["start"]) * frac
        else:
            t = ln["end"] if edge == "end" else ln["start"]
        resolved[key] = round(t, 3)
    return resolved


def write_timing_report(timing: dict, report_path: Path) -> None:
    md = [
        "# Timing Alignment Report",
        "",
        f"- **Audio duration**: `{timing['duration']:.3f}s`",
        f"- **Alignment mode**: `{timing['source']}`",
        f"- **Lines**: {len(timing['lines'])} | **Cues**: {len(timing['cues'])} | **Cards**: {len(timing['cards'])}",
        "",
        "## Lines",
        "",
        "| # | Start | End | Role | Direction | Text |",
        "|---:|---:|---:|---|---|---|",
    ]
    for i, ln in enumerate(timing["lines"]):
        text_preview = ln["text"].replace("|", "\\|")
        direction = ln.get("direction", "").replace("|", "\\|")
        md.append(f"| {i} | {ln['start']:.2f}s | {ln['end']:.2f}s | {ln['role']} | {direction} | {text_preview} |")

    if timing.get("cues"):
        md += ["", "## Sound Cues", "", "| Start | End | Kind | Cue |", "|---:|---:|---|---|"]
        for c in timing["cues"]:
            md.append(f"| {c['start']:.2f}s | {c['end']:.2f}s | {c['kind']} | {c['text']} |")

    if timing.get("anchors"):
        md += ["", "## Named Sync Anchors", ""]
        for k, v in timing["anchors"].items():
            md.append(f"- `{k}` = `{v:.3f}s`")

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(md) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Align drama script to audio using Whisper/RMS.")
    parser.add_argument("--audio", type=Path, required=True, help="Input audio file")
    parser.add_argument("--script", type=Path, default=None, help="Drama script file")
    parser.add_argument("--drama", type=Path, default=None, help="Optional drama.json (for anchors)")
    parser.add_argument("--output", type=Path, default=Path("tools/timing.json"))
    parser.add_argument("--report", type=Path, default=Path("timing-report.md"))
    parser.add_argument("--listenhub-transcript", type=Path, default=None, help="ListenHub cloud ASR transcript JSON (from listenhub_voice.py transcribe)")
    parser.add_argument("--whisper-model", type=Path, default=None, help="Path to ggml-*.bin for whisper-cli")
    parser.add_argument("--whisper-json", type=Path, default=None, help="Pre-existing whisper JSON tokens")
    parser.add_argument("--envelope-around", type=float, default=None, help="Inspect RMS strip around SEC and exit")
    parser.add_argument("--window", type=float, default=4.0, help="Half-window seconds for --envelope-around")
    parser.add_argument(
        "--max-caption-chars",
        type=int,
        default=24,
        help="Auto-split long lines into crisp 1-2 line captions (default: 24; 0 to disable)",
    )
    args = parser.parse_args()

    db_frames, duration = compute_rms_envelope(args.audio)
    if args.envelope_around is not None:
        print(format_envelope_strip(db_frames, args.envelope_around, args.window))
        return 0

    if not args.script:
        raise SystemExit("--script is required unless --envelope-around is specified.")

    parsed = parse_script_text(args.script.read_text(encoding="utf-8"))
    tokens = None
    source_mode = "rms_vad"

    if args.listenhub_transcript and args.listenhub_transcript.exists():
        raw = json.loads(args.listenhub_transcript.read_text(encoding="utf-8"))
        tokens = parse_listenhub_transcript(raw)
        if tokens:
            source_mode = "listenhub_asr_rms"
    elif args.whisper_json and args.whisper_json.exists():
        raw = json.loads(args.whisper_json.read_text(encoding="utf-8"))
        tokens = raw if isinstance(raw, list) else raw.get("tokens")
        source_mode = "whisper_json_rms"
    elif args.whisper_model:
        tokens = try_run_whisper(args.audio, args.whisper_model)
        if tokens:
            source_mode = "whisper_cli_rms"

    if tokens:
        aligned_lines = align_lines_whisper(parsed["lines"], tokens, duration, db_frames)
    else:
        islands = detect_speech_islands(db_frames)
        aligned_lines = align_lines_rms(parsed["lines"], islands, duration, db_frames)

    cues = place_cues(parsed["cues"], aligned_lines, duration)
    cards = build_setting_cards(parsed, aligned_lines, duration)

    anchors = {}
    if args.drama and args.drama.exists():
        drama_cfg = json.loads(args.drama.read_text(encoding="utf-8"))
        anchors = resolve_anchors(drama_cfg.get("anchors", []), aligned_lines)

    caption_lines = split_long_lines(aligned_lines, max_chars=args.max_caption_chars)

    timing = {
        "duration": duration,
        "source": source_mode,
        "lines": caption_lines,
        "cues": cues,
        "cards": cards,
        "anchors": anchors,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(timing, ensure_ascii=False, indent=2), encoding="utf-8")
    write_timing_report(timing, args.report)

    print(
        json.dumps(
            {
                "output": str(args.output),
                "report": str(args.report),
                "duration": duration,
                "mode": source_mode,
                "lines": len(aligned_lines),
                "cues": len(cues),
                "anchors": anchors,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
