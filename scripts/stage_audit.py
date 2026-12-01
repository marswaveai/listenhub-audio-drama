#!/usr/bin/env python3
"""
Staging audit for an audio-drama project — catches the compositing errors that
determinism, blank-frame, and broken-image guards cannot see.

Those guards prove the stage is *working*. They say nothing about whether a
character looks like they belong in the room: a figure twice the height of the
door, a pasted quilt on top of a bed that is already drawn in the plate, an
insert card blanketing the actor it was meant to support. Every one of those
renders perfectly and still looks broken.

Two subcommands:

  measure : Given a landmark in a plate (a door, a bed, a tent pole) whose real
            height you know, print the actor `maxHeight` and `bottom` values that
            keep a human at believable scale on that spot.

  audit   : Read drama.json, check every actor's placement against the frame and
            against the plate, print machine-checkable warnings, and render a
            contact sheet of one beat per scene with a 100px grid so a human (or a
            model) can actually look at the staging.

Usage:
    python3 scripts/stage_audit.py measure --plate my-drama/assets/img/bg_room.png \\
        --landmark 640,300,880,1010 --object-height 2.1 --human-height 1.72

    python3 scripts/stage_audit.py audit --project my-drama
    python3 scripts/stage_audit.py audit --project my-drama --beats 2,14,26,44 --no-render
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

STAGE_W = 1920
STAGE_H = 1080

# A believable human on a 1080p plate almost never fills more than this share of
# the frame; past it, the character reads as a sticker over the scenery.
DEFAULT_MAX_FRAME_RATIO = 0.55


def _resolve_asset(project_root: Path, src: str) -> Path | None:
    """drama.json src paths are relative to stage/index.html."""
    if not src:
        return None
    p = (project_root / "stage" / src).resolve()
    return p if p.exists() else None


def _image_aspect(path: Path | None) -> float:
    if not path:
        return 3 / 4
    try:
        from PIL import Image

        with Image.open(path) as im:
            return im.width / max(1, im.height)
    except Exception:
        return 3 / 4


def measure(
    landmark: tuple[float, float, float, float],
    object_height_m: float,
    human_height_m: float,
    foot_padding: int = 0,
) -> dict:
    """Landmark is (x1, y_top, x2, y_bottom) in stage pixels; its real height is known."""
    x1, y_top, x2, y_bottom = landmark
    px_height = abs(y_bottom - y_top)
    if px_height <= 1 or object_height_m <= 0:
        raise ValueError("Landmark needs a real pixel height and a real-world height.")
    px_per_m = px_height / object_height_m
    actor_px = round(human_height_m * px_per_m)
    return {
        "px_per_meter": round(px_per_m, 1),
        "maxHeight": actor_px,
        "bottom": round(STAGE_H - y_bottom) + foot_padding,
        "centerX": round((x1 + x2) / 2),
        "frame_ratio": round(actor_px / STAGE_H, 3),
    }


def analyze_staging(
    drama: dict,
    project_root: Path,
    max_frame_ratio: float = DEFAULT_MAX_FRAME_RATIO,
) -> list[dict]:
    """Pure check over the declarative timeline. Returns [{level, scene, code, message}]."""
    issues: list[dict] = []

    def add(level: str, scene: str, code: str, message: str) -> None:
        issues.append({"level": level, "scene": scene, "code": code, "message": message})

    scenes = drama.get("scenes") or []
    by_plate: dict[str, list[tuple[str, float]]] = {}

    for scene in scenes:
        sid = str(scene.get("id", "?"))
        actors = scene.get("actors") or []
        plate = str(scene.get("background", ""))
        for idx, spec in enumerate(actors):
            label = str(spec.get("id") or f"{sid}#actor{idx}")
            src = spec.get("src") or ""
            height = float(spec.get("maxHeight", 620))
            bottom = float(spec.get("bottom", 168))
            x = float(spec.get("x", 960))
            aspect = _image_aspect(_resolve_asset(project_root, src))
            width = height * aspect
            feet_y = STAGE_H - bottom
            top_y = feet_y - height
            ax1, ay1, ax2, ay2 = x - width / 2, top_y, x + width / 2, feet_y

            ratio = height / STAGE_H
            if ratio > max_frame_ratio:
                add(
                    "error",
                    sid,
                    "actor_oversized",
                    f"{label} is {height:.0f}px tall ({ratio:.0%} of the frame). "
                    f"Compare it to a door, bed or tent in the plate and re-measure with "
                    f"`stage_audit.py measure`; anything past {max_frame_ratio:.0%} reads as a sticker.",
                )
            if feet_y > STAGE_H + 60 or top_y < -60:
                add(
                    "error",
                    sid,
                    "actor_off_frame",
                    f"{label} spans y {top_y:.0f}..{feet_y:.0f} — it leaves the 1080 frame.",
                )
            if spec.get("groundShadow") is False and bottom > 60:
                add(
                    "warn",
                    sid,
                    "actor_no_shadow",
                    f"{label} has groundShadow off while standing {bottom:.0f}px above the frame edge — "
                    "with nothing anchoring it to the ground it will float.",
                )

            # Insert cards must not blanket the actor they are meant to support.
            for ins in scene.get("inserts") or []:
                if ins.get("mode") != "card":
                    continue
                cw = float(ins.get("cardWidth", 720))
                ch = float(ins.get("cardHeight", 460))
                pad = str(ins.get("padding", "0 96px 132px 96px")).split()
                bottom_pad = float(pad[2].replace("px", "")) if len(pad) == 4 else 132.0
                side_pad = float(pad[1].replace("px", "")) if len(pad) == 4 else 96.0
                pos = ins.get("position", "center")
                if pos == "right":
                    card = (STAGE_W - side_pad - cw, STAGE_H - bottom_pad - ch, STAGE_W - side_pad, STAGE_H - bottom_pad)
                elif pos == "left":
                    card = (side_pad, STAGE_H - bottom_pad - ch, side_pad + cw, STAGE_H - bottom_pad)
                else:
                    card = ((STAGE_W - cw) / 2, STAGE_H - bottom_pad - ch, (STAGE_W + cw) / 2, STAGE_H - bottom_pad)
                cx1, cy1, cx2, cy2 = card
                ox = max(0.0, min(ax2, cx2) - max(ax1, cx1))
                oy = max(0.0, min(ay2, cy2) - max(ay1, cy1))
                overlap = (ox * oy) / max(1.0, width * height)
                if overlap > 0.25:
                    add(
                        "error",
                        sid,
                        "insert_covers_actor",
                        f"card insert {ins.get('start')}-{ins.get('end')}s covers {overlap:.0%} of {label}. "
                        "Shrink the card or move the actor out from under it.",
                    )

            # Two figures standing on top of each other.
            for other_idx in range(idx + 1, len(actors)):
                o = actors[other_idx]
                oh = float(o.get("maxHeight", 620))
                ow = oh * _image_aspect(_resolve_asset(project_root, o.get("src") or ""))
                ox_ = float(o.get("x", 960))
                ofeet = STAGE_H - float(o.get("bottom", 168))
                ox1, oy1, ox2, oy2 = ox_ - ow / 2, ofeet - oh, ox_ + ow / 2, ofeet
                ix = max(0.0, min(ax2, ox2) - max(ax1, ox1))
                iy = max(0.0, min(ay2, oy2) - max(ay1, oy1))
                inter = ix * iy
                smaller = max(1.0, min(width * height, ow * oh))
                if inter / smaller > 0.55:
                    add(
                        "error",
                        sid,
                        "actors_overlap",
                        f"{label} and {o.get('id') or f'{sid}#actor{other_idx}'} overlap by {inter / smaller:.0%} — "
                        "one of them will read as standing inside the other.",
                    )

            if plate:
                by_plate.setdefault(plate, []).append((label, height))

    # The same plate reused at a different character size reads as the person
    # changing size between shots, which is what most "misaligned" impressions are.
    for plate, entries in by_plate.items():
        if len(entries) < 2:
            continue
        heights = [h for _, h in entries]
        if min(heights) > 0 and max(heights) / min(heights) > 1.15:
            add(
                "error",
                Path(plate).stem,
                "scale_jump_same_plate",
                f"{Path(plate).name} is used at {', '.join(f'{n}={h:.0f}px' for n, h in entries)}. "
                "A shared plate with a different actor size between scenes reads as the character "
                "changing size — keep one scale per plate and let the camera move instead.",
            )
    return issues


def _draw_grid(img):
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    for x in range(0, STAGE_W, 100):
        strong = x % 500 == 0
        d.line([(x, 0), (x, STAGE_H)], fill=(230, 60, 50) if strong else (235, 150, 140), width=2 if strong else 1)
        if strong:
            d.text((x + 4, 4), str(x), fill=(255, 230, 225))
    for y in range(0, STAGE_H, 100):
        strong = y % 500 == 0
        d.line([(0, y), (STAGE_W, y)], fill=(40, 130, 220) if strong else (150, 200, 235), width=2 if strong else 1)
        if strong:
            d.text((4, y + 2), str(y), fill=(220, 240, 255))
    return img


def render_contact_sheet(project: Path, beats: list[float], out_dir: Path, stage_rel: str = "stage/index.html") -> list[str]:
    import io

    from PIL import Image

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from render_video import HeadlessStageSession

    out_dir.mkdir(parents=True, exist_ok=True)
    thumbs = []
    with HeadlessStageSession(project, stage_rel, width=STAGE_W, height=STAGE_H, query="export=1&sub=0&prompt=0") as sess:
        for t in beats:
            png = sess.capture_frame_png(t)
            im = Image.open(io.BytesIO(png)).convert("RGB")
            _draw_grid(im)
            tile_path = out_dir / f"beat_{t:07.2f}s.png"
            im.save(tile_path)
            thumbs.append((t, im.resize((640, 360))))

    sheets = []
    for batch_start in range(0, len(thumbs), 4):
        batch = thumbs[batch_start:batch_start + 4]
        sheet = Image.new("RGB", (1280, 720), (14, 14, 16))
        for i, (t, thumb) in enumerate(batch):
            sheet.paste(thumb, ((i % 2) * 640, (i // 2) * 360))
        sheet_path = out_dir / f"sheet_{batch_start // 4 + 1}.png"
        sheet.save(sheet_path)
        sheets.append(str(sheet_path.resolve()))
    return sheets


def _default_beats(drama: dict, timing: dict | None) -> list[float]:
    beats: list[float] = [0.4]
    for scene in drama.get("scenes") or []:
        start, end = float(scene.get("start", 0)), float(scene.get("end", 0))
        if end - start > 2:
            beats.append(round((start + end) / 2, 2))
    if timing:
        for line in (timing.get("lines") or [])[:1]:
            pass
    return beats


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure and audit actor placement against a plate.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("measure", help="Turn a landmark's pixel height into actor maxHeight/bottom.")
    m.add_argument("--plate", type=Path, default=None, help="Plate image (for the report only)")
    m.add_argument("--landmark", required=True, help="x1,y_top,x2,y_bottom of a landmark whose real height you know")
    m.add_argument("--object-height", type=float, required=True, help="Real height of that landmark in metres")
    m.add_argument("--human-height", type=float, default=1.72, help="Real height of the character (default 1.72m)")
    m.add_argument("--foot-padding", type=int, default=0)

    a = sub.add_parser("audit", help="Check actor placement and render a gridded contact sheet.")
    a.add_argument("--project", type=Path, default=Path("."))
    a.add_argument("--beats", default=None, help="Comma-separated timestamps; default is one beat per scene")
    a.add_argument("--out-dir", type=Path, default=None, help="Where sheets go (default <project>/review/audit)")
    a.add_argument("--max-frame-ratio", type=float, default=DEFAULT_MAX_FRAME_RATIO)
    a.add_argument("--no-render", dest="render", action="store_false", help="Skip rendering, only run the checks")
    a.add_argument("--json", action="store_true")

    args = parser.parse_args()

    if args.cmd == "measure":
        x1, y1, x2, y2 = (float(v) for v in args.landmark.split(","))
        res = measure((x1, y1, x2, y2), args.object_height, args.human_height, args.foot_padding)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if args.plate:
            print(f"# apply in drama.json:  \"maxHeight\": {res['maxHeight']}, \"bottom\": {res['bottom']}, \"x\": {res['centerX']}")
        return 0

    project = args.project.resolve()
    drama = json.loads((project / "drama.json").read_text(encoding="utf-8"))
    timing_path = project / "tools" / "timing.json"
    timing = json.loads(timing_path.read_text(encoding="utf-8")) if timing_path.exists() else None

    issues = analyze_staging(drama, project, args.max_frame_ratio)
    errors = [i for i in issues if i["level"] == "error"]
    warns = [i for i in issues if i["level"] == "warn"]

    beats = (
        [float(v) for v in args.beats.split(",") if v.strip()]
        if args.beats
        else _default_beats(drama, timing)
    )
    sheets: list[str] = []
    if args.render:
        out_dir = args.out_dir or (project / "review" / "audit")
        sheets = render_contact_sheet(project, beats, out_dir)

    payload = {
        "ok": not errors,
        "errors": errors,
        "warnings": warns,
        "beats": beats,
        "sheets": sheets,
        "checklist": [
            "Every figure is the right size next to a door, bed or tent in the plate",
            "Every figure's feet land on the ground plane, not in the air",
            "The plate has no furniture the actor duplicates (two beds, two chairs)",
            "No insert card covers the actor it supports",
            "Two figures in one scene do not stand inside each other",
            "None of the actor's edges are sliced off by the frame",
        ],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for item in errors:
            print(f"ERROR [{item['scene']}] {item['code']}: {item['message']}")
        for item in warns:
            print(f"WARN  [{item['scene']}] {item['code']}: {item['message']}")
        if not issues:
            print("No placement problems found by the checks.")
        if sheets:
            print("\nLook at these before rendering:")
            for s in sheets:
                print(f"  {s}")
        print("\nManual checklist (the checks cannot see proportions):")
        for line in payload["checklist"]:
            print(f"  - {line}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
