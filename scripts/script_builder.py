#!/usr/bin/env python3
"""
Script builder & verbatim validator for cola-audio-drama.

Supports:
  1. fill        - Fill {{start~end}} verbatim anchors in prompt templates from source novel text
                   and verify zero skipped or duplicated characters.
  2. check       - Verify a completed drama script reproduces the source text verbatim.
  3. parse       - Parse a drama script into structured JSON (roles, ambience, music, readings, lines, cues).
  4. to-listenhub - Export parsed lines into ListenHub multi-speaker TTS JSON batches (fallback route).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ANCHOR_RE = re.compile(r"\{\{([^~{}]+?)~([^~{}]+?)\}\}")
LINE_RE = re.compile(r"^【([^】|｜]+?)(?:[|｜]([^】]+?))?】\s*(.*)$")
CUE_RE = re.compile(r"^〔([^：:〕]+)[：:]\s*(.+?)〕$")
READING_RE = re.compile(r"[“\"]([^”\"]+)[”\"]读作[“\"]([^”\"]+)[”\"]")

DEFAULT_CHARS_PER_MIN = 215


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def extract_body(script_text: str) -> str:
    m = re.search(r"===正文开始===(.*?)===正文结束===", script_text, flags=re.S)
    return m.group(1).strip() if m else script_text.strip()


def parse_script_text(script_text: str) -> dict:
    """Parse header sections (roles, ambience, music, readings) and body lines/cues."""
    sections = {"roles": [], "ambience": [], "music": [], "readings": []}

    # Extract readings anywhere in header
    header = script_text.split("===正文开始===")[0] if "===正文开始===" in script_text else ""
    for m in READING_RE.finditer(header):
        sections["readings"].append({"source": m.group(1), "reading": m.group(2)})

    # Extract bracketed header blocks
    current_sec = None
    for raw_line in header.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("【角色与音色】"):
            current_sec = "roles"
            continue
        if line.startswith("【声场与环境设计】") or line.startswith("【声场"):
            current_sec = "ambience"
            continue
        if line.startswith("【配乐】") or line.startswith("【配乐设计】"):
            current_sec = "music"
            continue
        if line.startswith("【总体要求】"):
            current_sec = None
            continue
        if current_sec and not line.startswith("==="):
            sections[current_sec].append(line)

    body = extract_body(script_text)
    items = []
    lines = []
    cues = []
    line_idx = 0
    cue_idx = 0

    for raw in body.splitlines():
        s = raw.strip()
        if not s:
            continue
        cm = CUE_RE.match(s)
        if cm:
            kind = cm.group(1).strip()
            content = cm.group(2).strip()
            timing_hint = "gap"
            if "同步" in content or "同时" in content:
                timing_hint = "sync_prev"
            elif "句尾" in content:
                timing_hint = "end_prev"
            cue_obj = {
                "id": f"cue-{cue_idx:03d}",
                "index": cue_idx,
                "kind": kind,
                "text": content,
                "timing_hint": timing_hint,
                "after_line": line_idx - 1,
            }
            cues.append(cue_obj)
            items.append({"type": "cue", **cue_obj})
            cue_idx += 1
            continue

        lm = LINE_RE.match(s)
        if lm:
            role = lm.group(1).strip()
            direction = (lm.group(2) or "").strip()
            text = lm.group(3).strip()
            line_obj = {
                "id": f"line-{line_idx:03d}",
                "index": line_idx,
                "role": role,
                "direction": direction,
                "text": text,
                "chars": len(normalize_ws(text)),
            }
            lines.append(line_obj)
            items.append({"type": "line", **line_obj})
            line_idx += 1
            continue

        # Plain narration fallback if unmarked
        line_obj = {
            "id": f"line-{line_idx:03d}",
            "index": line_idx,
            "role": "旁白",
            "direction": "",
            "text": s,
            "chars": len(normalize_ws(s)),
        }
        lines.append(line_obj)
        items.append({"type": "line", **line_obj})
        line_idx += 1

    total_chars = sum(ln["chars"] for ln in lines)
    return {
        "roles": sections["roles"],
        "ambience": sections["ambience"],
        "music": sections["music"],
        "readings": sections["readings"],
        "lines": lines,
        "cues": cues,
        "items": items,
        "stats": {
            "line_count": len(lines),
            "cue_count": len(cues),
            "spoken_chars": total_chars,
            "estimated_minutes": round(total_chars / DEFAULT_CHARS_PER_MIN, 2),
        },
    }


def slice_source(source: str, from_marker: str | None, to_marker: str | None, skips: list[str]) -> str:
    text = source
    if from_marker:
        idx = text.find(from_marker)
        if idx == -1:
            raise ValueError(f"--from marker not found: {from_marker!r}")
        text = text[idx:]
    if to_marker:
        idx = text.find(to_marker)
        if idx == -1:
            raise ValueError(f"--to marker not found: {to_marker!r}")
        text = text[:idx]
    if skips:
        skip_set = {sk.strip() for sk in skips if sk and sk.strip()}
        kept_lines = [ln for ln in text.splitlines() if ln.strip() not in skip_set]
        text = "\n".join(kept_lines)
    return text.strip()


def fill_templates(source_text: str, template_paths: list[Path], out_dir: Path | None) -> list[dict]:
    """Fill {{start~end}} anchors sequentially from source_text and verify full coverage."""
    cursor = 0
    results = []
    consumed_spans: list[tuple[int, int]] = []

    for tpl_path in template_paths:
        tpl_text = tpl_path.read_text(encoding="utf-8")

        def repl(match: re.Match) -> str:
            nonlocal cursor
            head = match.group(1)
            tail = match.group(2)
            start_pos = source_text.find(head, cursor)
            if start_pos == -1:
                raise ValueError(
                    f"[{tpl_path.name}] Anchor head not found after offset {cursor}: {head!r}"
                )
            end_pos = source_text.find(tail, start_pos + len(head))
            if end_pos == -1:
                raise ValueError(
                    f"[{tpl_path.name}] Anchor tail not found after offset {start_pos}: {tail!r}"
                )
            end_pos += len(tail)
            # Check skipped non-whitespace gap
            gap = normalize_ws(source_text[cursor:start_pos])
            if gap:
                raise ValueError(
                    f"[{tpl_path.name}] Skipped source text before {head!r}: {gap[:40]!r}"
                )
            span_text = source_text[start_pos:end_pos]
            consumed_spans.append((start_pos, end_pos))
            cursor = end_pos
            return span_text

        filled = ANCHOR_RE.sub(repl, tpl_text)
        out_path = (out_dir / tpl_path.with_suffix(".txt").name) if out_dir else tpl_path.with_suffix(".txt")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(filled, encoding="utf-8")

        parsed = parse_script_text(filled)
        results.append(
            {
                "template": str(tpl_path),
                "output": str(out_path),
                "prompt_chars": len(filled),
                "spoken_chars": parsed["stats"]["spoken_chars"],
                "estimated_minutes": parsed["stats"]["estimated_minutes"],
                "lines": parsed["stats"]["line_count"],
                "cues": parsed["stats"]["cue_count"],
            }
        )

    remaining = normalize_ws(source_text[cursor:])
    if remaining:
        raise ValueError(f"Unconsumed trailing source text ({len(remaining)} chars): {remaining[:40]!r}")
    return results


def verify_verbatim(source_text: str, script_paths: list[Path]) -> tuple[bool, str]:
    spoken_parts = []
    for sp in script_paths:
        parsed = parse_script_text(sp.read_text(encoding="utf-8"))
        spoken_parts.extend(ln["text"] for ln in parsed["lines"])
    joined_script = normalize_ws("".join(spoken_parts))
    norm_source = normalize_ws(source_text)
    if joined_script == norm_source:
        return True, f"Exact verbatim match ({len(norm_source)} chars)."

    # Find first mismatch
    limit = min(len(joined_script), len(norm_source))
    diff_at = limit
    for i in range(limit):
        if joined_script[i] != norm_source[i]:
            diff_at = i
            break
    ctx_s = norm_source[max(0, diff_at - 12) : diff_at + 24]
    ctx_j = joined_script[max(0, diff_at - 12) : diff_at + 24]
    return (
        False,
        f"Mismatch at char {diff_at} (source={len(norm_source)}, script={len(joined_script)}).\n"
        f"  Source: {ctx_s!r}\n  Script: {ctx_j!r}",
    )


def lint_seedaudio_prompt(text: str, max_chars: int = 1400) -> dict:
    """Validate a SeedAudio 1.5 timeline/drama prompt before calling ListenHub Voice API."""
    errors: list[str] = []
    warnings: list[str] = []
    char_count = len(text.strip())
    if char_count == 0:
        errors.append("Prompt text is empty.")
    if char_count > max_chars:
        errors.append(
            f"Prompt length is {char_count} chars (API max {max_chars}). Split into multiple parts or tighten wording."
        )

    # Check timeline segments like [0.0s:15.0s] or [0:15]
    seg_pat = re.compile(r"\[(\d+(?:\.\d+)?)s?\s*[:\-–~]\s*(\d+(?:\.\d+)?)s?\]")
    spans: list[tuple[float, float]] = []
    for line in text.splitlines():
        m = seg_pat.search(line)
        if m:
            s, e = float(m.group(1)), float(m.group(2))
            if e <= s:
                errors.append(f"Invalid timeline segment [{s}s:{e}s]: end must be > start.")
            else:
                spans.append((s, e))
                # Estimate spoken density inside quotes on this line
                quoted = "".join(re.findall(r"[“\"「]([^”\"」]+)[”\"」]", line))
                zh_chars = len(re.findall(r"[\u4e00-\u9fff]", quoted))
                dur = e - s
                if zh_chars > 0 and dur > 0 and (zh_chars / dur) > 4.2:
                    warnings.append(
                        f"Segment [{s:.1f}s:{e:.1f}s] has {zh_chars} Chinese chars in {dur:.1f}s "
                        f"({zh_chars/dur:.1f} chars/s > 4.2); speech may feel rushed."
                    )

    for prev, cur in zip(spans, spans[1:]):
        if cur[0] + 0.05 < prev[1]:
            errors.append(f"Overlapping timeline segments: [{prev[0]}s:{prev[1]}s] and [{cur[0]}s:{cur[1]}s].")
        elif cur[0] - prev[1] > 1.0:
            warnings.append(f"Timeline gap > 1.0s between {prev[1]}s and {cur[0]}s.")

    vague_words = ["高级的音乐", "好听的音乐", "震撼的音效", "很有感觉", "cinematic music", "nice sound"]
    for vw in vague_words:
        if vw.lower() in text.lower():
            warnings.append(f"Vague acoustic phrase {vw!r}: describe concrete instruments, textures, and distance instead.")

    return {
        "ok": len(errors) == 0,
        "chars": char_count,
        "max_chars": max_chars,
        "segments": len(spans),
        "errors": errors,
        "warnings": warnings,
    }


def export_seedaudio_text(parsed: dict, max_chars: int = 1400) -> dict:
    """Export a parsed drama script into a clean SeedAudio 1.5 prompt ready for listenhub_voice.py."""
    blocks: list[str] = []
    if parsed.get("roles"):
        blocks.append("【角色与音色】\n" + "\n".join(parsed["roles"]))
    if parsed.get("ambience"):
        blocks.append("【声场与环境设计】\n" + "\n".join(parsed["ambience"]))
    if parsed.get("music"):
        blocks.append("【配乐】\n" + "\n".join(parsed["music"]))

    body_lines: list[str] = []
    cue_map: dict[int, list[dict]] = {}
    for c in parsed.get("cues", []):
        cue_map.setdefault(int(c.get("after_line", -1)), []).append(c)

    for c in cue_map.get(-1, []):
        body_lines.append(f"〔{c['kind']}：{c['text']}〕" if c.get("kind") else f"〔{c['text']}〕")
    for idx, ln in enumerate(parsed.get("lines", [])):
        dir_part = f"（{ln['direction']}）" if ln.get("direction") else ""
        body_lines.append(f"{ln['role']}{dir_part}：{ln['text']}")
        for c in cue_map.get(idx, []):
            body_lines.append(f"〔{c['kind']}：{c['text']}〕" if c.get("kind") else f"〔{c['text']}〕")

    blocks.append("\n".join(body_lines))
    prompt_text = "\n\n".join(b for b in blocks if b.strip()).strip()
    lint = lint_seedaudio_prompt(prompt_text, max_chars=max_chars)
    return {"prompt": prompt_text, "lint": lint}


def _split_sentence_chunks(text: str, max_chars: int = 24) -> list[str]:
    """Split a long caption line into natural punctuation-aligned chunks <= max_chars."""
    s = (text or "").strip()
    if not s or max_chars <= 0:
        return [s] if s else []
    # Treat mostly-Latin lines with a wider character budget (~2.6x CJK width)
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", s))
    eff_limit = max_chars if cjk_count >= max(3, len(s) * 0.25) else int(max_chars * 2.6)
    if len(s) <= eff_limit:
        return [s]

    # Step 1: split on strong sentence breaks first, keeping trailing punctuation
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?；;])", s) if p.strip()]
    # Step 2: refine any piece still exceeding eff_limit on commas/pauses
    refined: list[str] = []
    for part in parts:
        if len(part) <= eff_limit:
            refined.append(part)
            continue
        sub = [p.strip() for p in re.split(r"(?<=[，,、：:])", part) if p.strip()]
        for piece in sub:
            if len(piece) <= eff_limit:
                refined.append(piece)
            else:
                # Hard wrap fallback if no punctuation exists
                for i in range(0, len(piece), eff_limit):
                    refined.append(piece[i : i + eff_limit])

    # Step 3: greedily merge short adjacent pieces back up to eff_limit
    merged: list[str] = []
    for piece in refined:
        if merged and len(merged[-1]) + len(piece) <= eff_limit:
            joiner = " " if (re.search(r"[A-Za-z0-9]$", merged[-1]) and re.match(r"^[A-Za-z0-9]", piece)) else ""
            merged[-1] = merged[-1] + joiner + piece
        else:
            merged.append(piece)
    return merged


def split_long_lines(timed_lines: list[dict], max_chars: int = 24) -> list[dict]:
    """Split long timed subtitle entries proportionally by character length to prevent 3-line clutter."""
    if max_chars <= 0:
        return timed_lines
    out: list[dict] = []
    for ln in timed_lines:
        chunks = _split_sentence_chunks(ln.get("text", ""), max_chars=max_chars)
        if len(chunks) <= 1:
            out.append(ln)
            continue
        start = float(ln["start"])
        end = float(ln["end"])
        span = max(0.15, end - start)
        weights = [max(1, len(normalize_ws(c))) for c in chunks]
        total_w = sum(weights)
        acc = 0
        for idx, (chunk, w) in enumerate(zip(chunks, weights)):
            s = round(start + span * (acc / total_w), 3)
            acc += w
            e = round(start + span * (acc / total_w), 3)
            sub_id = f"{ln.get('id', 'line')}{chr(ord('a') + idx)}" if idx < 26 else f"{ln.get('id', 'line')}_{idx}"
            entry = dict(ln)
            entry["id"] = sub_id
            entry["text"] = chunk
            entry["start"] = s
            entry["end"] = max(round(s + 0.12, 3), e)
            out.append(entry)
    return out


def export_listenhub_batches(parsed: dict, speaker_map: dict[str, str], max_chars_per_batch: int = 1200) -> dict:
    """Convert parsed lines into ListenHub multi-speaker TTS batches (fallback route)."""
    default_speaker = speaker_map.get("旁白") or next(iter(speaker_map.values()), "SPEAKER_ID_REQUIRED")
    batches = []
    cur_batch = []
    cur_chars = 0
    unmapped = set()

    for ln in parsed["lines"]:
        role = ln["role"]
        spk = speaker_map.get(role)
        if not spk:
            unmapped.add(role)
            spk = default_speaker
        entry = {
            "line_id": ln["id"],
            "role": role,
            "direction": ln["direction"],
            "speaker_id": spk,
            "content": ln["text"],
        }
        if cur_batch and cur_chars + ln["chars"] > max_chars_per_batch:
            batches.append(cur_batch)
            cur_batch = []
            cur_chars = 0
        cur_batch.append(entry)
        cur_chars += ln["chars"]

    if cur_batch:
        batches.append(cur_batch)

    return {
        "mode": "listenhub_create_speech",
        "unmapped_roles": sorted(unmapped),
        "batch_count": len(batches),
        "batches": [
            {
                "batch_index": idx,
                "line_ids": [x["line_id"] for x in b],
                "scripts": [{"speaker_id": x["speaker_id"], "content": x["content"]} for x in b],
                "metadata": b,
            }
            for idx, b in enumerate(batches)
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build, verify, and parse audio-drama scripts.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fill = sub.add_parser("fill", help="Fill {{start~end}} anchors from source text.")
    p_fill.add_argument("source", type=Path)
    p_fill.add_argument("templates", nargs="+", type=Path)
    p_fill.add_argument("--from", dest="from_marker", default=None)
    p_fill.add_argument("--to", dest="to_marker", default=None)
    p_fill.add_argument("--skip", action="append", default=[])
    p_fill.add_argument("--out-dir", type=Path, default=None)

    p_check = sub.add_parser("check", help="Check scripts match source text verbatim.")
    p_check.add_argument("source", type=Path)
    p_check.add_argument("scripts", nargs="+", type=Path)
    p_check.add_argument("--from", dest="from_marker", default=None)
    p_check.add_argument("--to", dest="to_marker", default=None)
    p_check.add_argument("--skip", action="append", default=[])

    p_parse = sub.add_parser("parse", help="Parse a script into JSON.")
    p_parse.add_argument("script", type=Path)
    p_parse.add_argument("-o", "--output", type=Path, default=None)

    p_lh = sub.add_parser("to-listenhub", help="Export script lines for fallback TTS create_speech.")
    p_lh.add_argument("script", type=Path)
    p_lh.add_argument("--speakers", type=Path, required=True, help="JSON mapping role -> speaker_id")
    p_lh.add_argument("--max-chars", type=int, default=1200)
    p_lh.add_argument("-o", "--output", type=Path, default=None)

    p_sa = sub.add_parser("to-seedaudio", help="Export clean prompt text for ListenHub SeedAudio 1.5 API.")
    p_sa.add_argument("script", type=Path)
    p_sa.add_argument("--max-chars", type=int, default=1400)
    p_sa.add_argument("-o", "--output", type=Path, default=None, help="Write raw prompt text to file")

    p_lint = sub.add_parser("lint-seedaudio", help="Lint a SeedAudio 1.5 prompt file (1400-char limit, pacing, timelines).")
    p_lint.add_argument("prompt_file", type=Path)
    p_lint.add_argument("--max-chars", type=int, default=1400)

    args = parser.parse_args()

    if args.cmd == "fill":
        src = slice_source(args.source.read_text(encoding="utf-8"), args.from_marker, args.to_marker, args.skip)
        res = fill_templates(src, args.templates, args.out_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "check":
        src = slice_source(args.source.read_text(encoding="utf-8"), args.from_marker, args.to_marker, args.skip)
        ok, msg = verify_verbatim(src, args.scripts)
        print(msg)
        return 0 if ok else 1

    if args.cmd == "parse":
        parsed = parse_script_text(args.script.read_text(encoding="utf-8"))
        out_str = json.dumps(parsed, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(out_str, encoding="utf-8")
        else:
            print(out_str)
        return 0

    if args.cmd == "to-listenhub":
        parsed = parse_script_text(args.script.read_text(encoding="utf-8"))
        speaker_map = json.loads(args.speakers.read_text(encoding="utf-8"))
        payload = export_listenhub_batches(parsed, speaker_map, args.max_chars)
        out_str = json.dumps(payload, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(out_str, encoding="utf-8")
        else:
            print(out_str)
        return 0

    if args.cmd == "to-seedaudio":
        parsed = parse_script_text(args.script.read_text(encoding="utf-8"))
        res = export_seedaudio_text(parsed, max_chars=args.max_chars)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(res["prompt"] + "\n", encoding="utf-8")
        print(json.dumps(res["lint"], ensure_ascii=False, indent=2))
        return 0 if res["lint"]["ok"] else 1

    if args.cmd == "lint-seedaudio":
        text = args.prompt_file.read_text(encoding="utf-8")
        report = lint_seedaudio_prompt(text, max_chars=args.max_chars)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
