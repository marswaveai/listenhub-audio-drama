#!/usr/bin/env python3
"""
ListenHub Audio Mixer & Exact Timing Builder (Route A).

Takes ordered voice clip files (fallback line-by-line TTS route)
plus optional scene BGM files and optional
SFX files, and produces:
  1. A clean mastered stereo audio track (voice in front, BGM sidechain-ducked beneath speech)
  2. An exact timing.json with zero alignment drift when clips correspond to script lines.

Usage:
  python3 scripts/mix_audio.py --plan tools/mix_plan.json --output audio/master.m4a --timing tools/timing.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_builder import split_long_lines  # noqa: E402


def probe_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


def run_ffmpeg(args: list[str]) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    subprocess.run(cmd, check=True)


def build_voice_track(plan: dict, tmp_dir: Path, base_dir: Path) -> tuple[Path, list[dict], float]:
    """Concatenate ordered clips with lead/gap/tail silences and record exact timestamps."""
    lead = float(plan.get("lead_silence", 0.6))
    tail = float(plan.get("tail_silence", 1.2))
    sample_rate = int(plan.get("sample_rate", 44100))

    clips = plan.get("clips", [])
    if not clips:
        raise ValueError("mix_plan.json must contain a non-empty 'clips' list.")

    # Normalize each clip to 44.1kHz stereo wav and assemble with exact adelay
    norm_paths: list[tuple[Path, float, dict]] = []
    cursor = lead
    timed_lines: list[dict] = []

    for idx, clip in enumerate(clips):
        src = Path(clip["file"])
        if not src.is_absolute():
            src = (base_dir / src).resolve()
        if not src.exists():
            raise FileNotFoundError(f"Clip audio not found: {src}")

        trim_start = float(clip.get("trim_start", 0.0))
        trim_end = clip.get("trim_end")
        norm_wav = tmp_dir / f"clip_{idx:04d}.wav"
        ff_args = ["-i", str(src)]
        if trim_start > 0:
            ff_args += ["-ss", f"{trim_start:.3f}"]
        if trim_end is not None:
            ff_args += ["-to", f"{float(trim_end):.3f}"]
        ff_args += [
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(norm_wav),
        ]
        run_ffmpeg(ff_args)
        dur = probe_duration(norm_wav)

        start_t = round(cursor, 3)
        end_t = round(cursor + dur, 3)
        norm_paths.append((norm_wav, start_t, clip))

        # Support either 1 line per clip or multiple lines proportioned inside a batch clip
        if "lines" in clip and clip["lines"]:
            sub_lines = clip["lines"]
            weights = [max(1, len(str(x.get("text", "")).strip())) for x in sub_lines]
            total_w = sum(weights)
            sub_cursor = start_t
            for sub, w in zip(sub_lines, weights):
                seg_dur = dur * (w / total_w)
                timed_lines.append(
                    {
                        "id": sub.get("id", f"line-{len(timed_lines):03d}"),
                        "role": sub.get("role", "旁白"),
                        "direction": sub.get("direction", ""),
                        "text": sub.get("text", ""),
                        "start": round(sub_cursor, 3),
                        "end": round(sub_cursor + seg_dur, 3),
                        "confidence": "batch_proportional",
                    }
                )
                sub_cursor += seg_dur
        else:
            timed_lines.append(
                {
                    "id": clip.get("id", f"line-{len(timed_lines):03d}"),
                    "role": clip.get("role", "旁白"),
                    "direction": clip.get("direction", ""),
                    "text": clip.get("text", ""),
                    "start": start_t,
                    "end": end_t,
                    "confidence": "exact",
                }
            )

        gap = float(clip.get("gap_after", 0.35))
        cursor = end_t + gap

    total_dur = round(cursor + tail, 3)

    # Mix all delayed voice clips onto a silent canvas of exact total_dur
    voice_wav = tmp_dir / "voice_bus.wav"
    ff_inputs = ["-f", "lavfi", "-t", f"{total_dur:.3f}", "-i", f"anullsrc=r={sample_rate}:cl=stereo"]
    filter_parts = []
    mix_labels = ["[0:a]"]
    for i, (wav_path, start_t, clip) in enumerate(norm_paths, start=1):
        ff_inputs += ["-i", str(wav_path)]
        delay_ms = int(round(start_t * 1000))
        vol = float(clip.get("volume", 1.0))
        filter_parts.append(
            f"[{i}:a]volume={vol:.3f},adelay={delay_ms}|{delay_ms}[v{i}]"
        )
        mix_labels.append(f"[v{i}]")

    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0[vout]"
    )
    run_ffmpeg(
        [
            *ff_inputs,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[vout]",
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(voice_wav),
        ]
    )
    return voice_wav, timed_lines, total_dur


def mix_with_bgm_and_sfx(
    voice_wav: Path,
    total_dur: float,
    plan: dict,
    tmp_dir: Path,
    base_dir: Path,
    output_path: Path,
) -> None:
    sample_rate = int(plan.get("sample_rate", 44100))
    bgm_list = plan.get("bgm", [])
    sfx_list = plan.get("sfx", [])

    ff_inputs = ["-i", str(voice_wav)]
    filter_parts = []
    input_idx = 1

    # Build BGM bus (if any) and sidechain-duck it under the voice bus
    has_bgm = False
    bgm_labels = []
    for item in bgm_list:
        src = Path(item["file"])
        if not src.is_absolute():
            src = (base_dir / src).resolve()
        if not src.exists():
            raise FileNotFoundError(f"BGM file not found: {src}")
        start_t = float(item.get("start", 0.0))
        end_t = float(item.get("end", total_dur))
        seg_dur = max(0.2, min(total_dur, end_t) - start_t)
        fade_in = float(item.get("fade_in", 1.0))
        fade_out = float(item.get("fade_out", 1.5))
        vol = float(item.get("volume", 0.24))
        delay_ms = int(round(start_t * 1000))

        # Loop BGM if shorter than segment
        ff_inputs += ["-stream_loop", "-1", "-i", str(src)]
        lbl = f"bgm{input_idx}"
        fade_out_st = max(0.0, seg_dur - fade_out)
        filter_parts.append(
            f"[{input_idx}:a]atrim=0:{seg_dur:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={min(fade_in, seg_dur/2):.3f},"
            f"afade=t=out:st={fade_out_st:.3f}:d={min(fade_out, seg_dur/2):.3f},"
            f"volume={vol:.3f},adelay={delay_ms}|{delay_ms}[{lbl}]"
        )
        bgm_labels.append(f"[{lbl}]")
        input_idx += 1
        has_bgm = True

    sfx_labels = []
    for item in sfx_list:
        src = Path(item["file"])
        if not src.is_absolute():
            src = (base_dir / src).resolve()
        if not src.exists():
            raise FileNotFoundError(f"SFX file not found: {src}")
        at_t = float(item.get("at", 0.0))
        vol = float(item.get("volume", 0.65))
        delay_ms = int(round(at_t * 1000))
        ff_inputs += ["-i", str(src)]
        lbl = f"sfx{input_idx}"
        filter_parts.append(f"[{input_idx}:a]volume={vol:.3f},adelay={delay_ms}|{delay_ms}[{lbl}]")
        sfx_labels.append(f"[{lbl}]")
        input_idx += 1

    if has_bgm:
        filter_parts.append("[0:a]asplit=2[voice_main][voice_sc]")
        if len(bgm_labels) > 1:
            filter_parts.append(
                f"{''.join(bgm_labels)}amix=inputs={len(bgm_labels)}:duration=longest:normalize=0[bgm_raw]"
            )
            bgm_in = "[bgm_raw]"
        else:
            bgm_in = bgm_labels[0]
        # Sidechain compress BGM by ~10-12dB whenever voice is active
        filter_parts.append(
            f"{bgm_in}[voice_sc]sidechaincompress=threshold=0.025:ratio=6:attack=40:release=320[bgm_ducked]"
        )
        final_inputs = ["[voice_main]", "[bgm_ducked]", *sfx_labels]
    else:
        final_inputs = ["[0:a]", *sfx_labels]

    if len(final_inputs) == 1:
        filter_parts.append(f"{final_inputs[0]}alimiter=limit=0.95[master]")
    else:
        filter_parts.append(
            f"{''.join(final_inputs)}amix=inputs={len(final_inputs)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95[master]"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    ext = output_path.suffix.lower()
    codec_args = (
        ["-c:a", "pcm_s16le"]
        if ext == ".wav"
        else ["-c:a", "libmp3lame", "-b:a", "192k"]
        if ext == ".mp3"
        else ["-c:a", "aac", "-b:a", "192k"]
    )

    run_ffmpeg(
        [
            *ff_inputs,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[master]",
            "-t",
            f"{total_dur:.3f}",
            "-ar",
            str(sample_rate),
            "-ac",
            "2",
            *codec_args,
            str(output_path),
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Mix ListenHub voice clips + BGM and export exact timing.json.")
    parser.add_argument("--plan", type=Path, required=True, help="Path to mix_plan.json")
    parser.add_argument("--output", type=Path, required=True, help="Master audio output (.m4a/.mp3/.wav)")
    parser.add_argument("--timing", type=Path, default=None, help="Optional path to write timing.json")
    parser.add_argument(
        "--max-caption-chars",
        type=int,
        default=24,
        help="Auto-split long lines into crisp 1-2 line captions (default: 24; 0 to disable)",
    )
    args = parser.parse_args()

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    base_dir = args.plan.parent.resolve()

    with tempfile.TemporaryDirectory(prefix="cola_mix_") as td:
        tmp_dir = Path(td)
        voice_wav, timed_lines, total_dur = build_voice_track(plan, tmp_dir, base_dir)
        mix_with_bgm_and_sfx(voice_wav, total_dur, plan, tmp_dir, base_dir, args.output)

    caption_lines = split_long_lines(timed_lines, max_chars=args.max_caption_chars)

    timing_obj = {
        "duration": total_dur,
        "source": "listenhub_mix",
        "lines": caption_lines,
        "cues": plan.get("cues", []),
        "cards": plan.get("cards", []),
        "anchors": plan.get("anchors", {}),
    }
    if args.timing:
        args.timing.parent.mkdir(parents=True, exist_ok=True)
        args.timing.write_text(json.dumps(timing_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "output": str(args.output),
                "duration": total_dur,
                "lines": len(timed_lines),
                "timing": str(args.timing) if args.timing else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
