#!/usr/bin/env python3
"""
Local Image Post-Processing Pipeline for cola-audio-drama (Pillow + NumPy).

Fixes Seedream 5.5 stills locally without wasting extra generations:
  - unwhite : Border flood-fill background removal (preserves bright interiors)
  - lumakey : Dark-ink / silhouette extraction on light paper
  - trim    : Tight alpha crop + records foot/center anchor metadata into manifest.json
  - level   : Straighten horizontal edge drift on parallax ground/building strips
  - loop    : Seamless horizontal tile via cross-fade wrap
  - split   : Split a separated horizontal sprite sheet into individual PNGs
  - puppet  : Add paper-cut rim border + soft drop shadow from style preset
  - grade   : Adjust brightness / contrast / saturation / warm tint
  - --preview : Composite cutouts onto a checkerboard contact sheet for quick QA

Usage:
  python3 scripts/prep_assets.py tools/prep.json --out-dir assets/img --style copperplate
  python3 scripts/prep_assets.py --preview assets/img/char_idle.png assets/img/prop_bag.png -o review/alpha-check.png
"""

from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

SKILL_ROOT = Path(__file__).resolve().parent.parent
STYLES_PATH = SKILL_ROOT / "assets" / "styles.json"


def load_style(style_key: str) -> dict:
    styles = json.loads(STYLES_PATH.read_text(encoding="utf-8"))
    if style_key not in styles:
        raise ValueError(f"Unknown style preset: {style_key!r}. Available: {list(styles.keys())}")
    return styles[style_key]


def op_unwhite(
    img: Image.Image,
    threshold: int = 28,
    feather: int = 12,
    sample_border: bool = True,
    remove_holes: bool = False,
    min_hole_area: int = 600,
) -> Image.Image:
    """Flood-fill from edges (and optionally large enclosed background holes like under arms/staffs)."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.int16)
    h, w, _ = arr.shape

    if sample_border:
        corners = np.vstack(
            [
                arr[0, :, :3],
                arr[h - 1, :, :3],
                arr[:, 0, :3],
                arr[:, w - 1, :3],
            ]
        )
        bg_rgb = np.median(corners, axis=0)
    else:
        bg_rgb = np.array([255, 255, 255], dtype=np.float64)

    dist = np.sqrt(np.sum((arr[:, :, :3] - bg_rgb) ** 2, axis=2))
    hard_tol = float(threshold) * 1.732
    soft_tol = float(threshold + feather) * 1.732

    visited = np.zeros((h, w), dtype=bool)
    bg_mask = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    # Seed from border pixels close to background color
    for x in range(w):
        for y in (0, h - 1):
            if dist[y, x] <= soft_tol and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if dist[y, x] <= soft_tol and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        cy, cx = q.popleft()
        bg_mask[cy, cx] = True
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx]:
                if dist[ny, nx] <= soft_tol:
                    visited[ny, nx] = True
                    q.append((ny, nx))

    # Optional enclosed background hole removal (e.g. gap between arm, torso, and wooden staff)
    if remove_holes:
        cand = (dist <= hard_tol) & (~bg_mask)
        hole_visited = np.zeros((h, w), dtype=bool)
        ys, xs = np.where(cand)
        for sy, sx in zip(ys, xs):
            if hole_visited[sy, sx]:
                continue
            comp: list[tuple[int, int]] = []
            hq: deque[tuple[int, int]] = deque([(int(sy), int(sx))])
            hole_visited[sy, sx] = True
            while hq:
                cy, cx = hq.popleft()
                comp.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and cand[ny, nx] and not hole_visited[ny, nx]:
                        hole_visited[ny, nx] = True
                        hq.append((ny, nx))
            if len(comp) >= min_hole_area:
                # Expand slightly into soft_tol rim for clean anti-aliased edge
                eq: deque[tuple[int, int]] = deque(comp)
                for py, px in comp:
                    bg_mask[py, px] = True
                while eq:
                    cy, cx = eq.popleft()
                    for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                        if 0 <= ny < h and 0 <= nx < w and not bg_mask[ny, nx] and dist[ny, nx] <= soft_tol:
                            bg_mask[ny, nx] = True
                            eq.append((ny, nx))

    out = arr.copy()
    alpha = out[:, :, 3].astype(np.float32)
    # Soft feather near the boundary
    bg_dist = dist[bg_mask]
    bg_alpha = np.where(
        bg_dist <= hard_tol,
        0.0,
        np.clip((bg_dist - hard_tol) / max(1.0, soft_tol - hard_tol), 0.0, 1.0) * 255.0,
    )
    alpha[bg_mask] = np.minimum(alpha[bg_mask], bg_alpha)
    out[:, :, 3] = np.clip(alpha, 0, 255)
    return Image.fromarray(out.astype(np.uint8), "RGBA")


def op_lumakey(img: Image.Image, white_point: int = 235, black_point: int = 40) -> Image.Image:
    """Turn dark ink/silhouettes on light paper into alpha transparency."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.float32)
    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    alpha = np.clip((white_point - luma) / max(1.0, float(white_point - black_point)), 0.0, 1.0) * 255.0
    arr[:, :, 3] = np.minimum(arr[:, :, 3], alpha)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def op_despeckle(
    img: Image.Image,
    min_area: int = 800,
    alpha_threshold: int = 12,
    harden: int = 0,
) -> Image.Image:
    """Delete tiny stray alpha islands (faint paper noise, dust) that inflate the trim bounding box.

    `harden` first collapses very low alpha (anti-aliasing haze) to fully transparent so the
    silhouette stays crisp; `min_area` then drops any remaining island smaller than that many px.
    """
    rgba = img.convert("RGBA")
    arr = np.array(rgba)
    alpha = arr[:, :, 3]
    if harden > 0:
        alpha = np.where(alpha < int(harden), 0, alpha).astype(np.uint8)

    mask = alpha > int(alpha_threshold)
    if not mask.any():
        arr[:, :, 3] = alpha
        return Image.fromarray(arr, "RGBA")

    try:
        from scipy import ndimage  # optional accelerator

        labels, count = ndimage.label(mask)
        if count == 0:
            arr[:, :, 3] = alpha
            return Image.fromarray(arr, "RGBA")
        sizes = ndimage.sum(mask, labels, range(1, count + 1))
        keep_ids = np.zeros(count + 1, dtype=bool)
        keep_ids[1:] = sizes >= float(min_area)
        keep = keep_ids[labels]
    except Exception:
        keep = _bfs_keep(mask, int(min_area))

    arr[:, :, 3] = np.where(keep, alpha, 0).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _bfs_keep(mask: np.ndarray, min_area: int) -> np.ndarray:
    """Fallback connected-component filter without scipy (4-neighbour BFS)."""
    from collections import deque

    h, w = mask.shape
    visited = np.zeros((h, w), dtype=bool)
    keep = np.zeros((h, w), dtype=bool)
    ys, xs = np.where(mask)
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if visited[sy, sx]:
            continue
        comp: list[tuple[int, int]] = []
        q = deque([(sy, sx)])
        visited[sy, sx] = True
        while q:
            cy, cx = q.popleft()
            comp.append((cy, cx))
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
        if len(comp) >= min_area:
            for cy, cx in comp:
                keep[cy, cx] = True
    return keep


def op_inset(img: Image.Image, px: int = 8) -> Image.Image:
    """Trim a few px off every edge to discard generator border lines/frame artifacts."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = max(0, int(px))
    if px * 2 >= min(w, h):
        return rgba
    return rgba.crop((px, px, w - px, h - px))


def op_trim(img: Image.Image, pad: int = 4) -> tuple[Image.Image, dict]:
    """Crop transparent margins and return foot/center anchor metadata."""
    rgba = img.convert("RGBA")
    orig_w, orig_h = rgba.size
    alpha = np.array(rgba.getchannel("A"))
    ys, xs = np.where(alpha > 8)
    if len(xs) == 0:
        return rgba, {
            "orig_size": [orig_w, orig_h],
            "size": [orig_w, orig_h],
            "crop_box": [0, 0, orig_w, orig_h],
            "foot_y": orig_h,
            "center_x": orig_w // 2,
        }
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(orig_w, int(xs.max()) + 1 + pad)
    y1 = min(orig_h, int(ys.max()) + 1 + pad)
    cropped = rgba.crop((x0, y0, x1, y1))
    # Compute foot center using bottom 8% of opaque pixels
    crop_alpha = np.array(cropped.getchannel("A"))
    cy, cx = np.where(crop_alpha > 16)
    max_y = int(cy.max()) if len(cy) else cropped.height - 1
    foot_band = cx[cy >= max_y - max(4, int(cropped.height * 0.08))]
    foot_cx = int(np.median(foot_band)) if len(foot_band) else cropped.width // 2
    meta = {
        "orig_size": [orig_w, orig_h],
        "size": [cropped.width, cropped.height],
        "crop_box": [x0, y0, x1, y1],
        "foot_y": max_y,
        "foot_x": foot_cx,
        "bottom_pad": int(cropped.height - 1 - max_y),
    }
    return cropped, meta


def op_level(img: Image.Image, edge: str = "top") -> Image.Image:
    """Correct mild linear tilt on a horizontal parallax strip by shifting columns vertically."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba)
    h, w, _ = arr.shape
    alpha = arr[:, :, 3] > 24
    col_edges = []
    col_xs = []
    for x in range(w):
        ys = np.where(alpha[:, x])[0]
        if len(ys) > 0:
            col_xs.append(x)
            col_edges.append(int(ys[0] if edge == "top" else ys[-1]))
    if len(col_xs) < 10:
        return rgba
    slope, intercept = np.polyfit(np.array(col_xs, dtype=np.float64), np.array(col_edges, dtype=np.float64), 1)
    mid_y = slope * (w / 2.0) + intercept
    out = np.zeros_like(arr)
    for x in range(w):
        shift = int(round(mid_y - (slope * x + intercept)))
        if shift == 0:
            out[:, x, :] = arr[:, x, :]
        elif shift > 0 and shift < h:
            out[shift:, x, :] = arr[: h - shift, x, :]
        elif shift < 0 and -shift < h:
            s = -shift
            out[: h - s, x, :] = arr[s:, x, :]
    return Image.fromarray(out, "RGBA")


def op_loop(img: Image.Image, overlap_px: int = 240) -> Image.Image:
    """Make a horizontal strip seamlessly tileable by cross-fading tail into head."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.float32)
    h, w, _ = arr.shape
    ov = max(16, min(overlap_px, w // 3))
    out_w = w - ov
    head = arr[:, :ov, :]
    tail = arr[:, w - ov :, :]
    ramp = np.linspace(0.0, 1.0, ov, dtype=np.float32)[None, :, None]
    blended = tail * (1.0 - ramp) + head * ramp
    out = np.concatenate([blended, arr[:, ov:out_w, :]], axis=1)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


def op_split(img: Image.Image, min_width: int = 16, pad: int = 4) -> list[Image.Image]:
    """Split a horizontal sprite sheet along empty transparent columns."""
    rgba = img.convert("RGBA")
    alpha = np.array(rgba.getchannel("A"))
    col_has = np.any(alpha > 16, axis=0)
    parts: list[Image.Image] = []
    start = None
    for x, active in enumerate(col_has):
        if active and start is None:
            start = x
        elif not active and start is not None:
            if x - start >= min_width:
                sub, _ = op_trim(rgba.crop((start, 0, x, rgba.height)), pad=pad)
                parts.append(sub)
            start = None
    if start is not None and (rgba.width - start) >= min_width:
        sub, _ = op_trim(rgba.crop((start, 0, rgba.width, rgba.height)), pad=pad)
        parts.append(sub)
    return parts


def op_puppet(img: Image.Image, puppet_cfg: dict) -> Image.Image:
    """Add handcrafted paper-cut rim border and soft drop shadow around an RGBA cutout."""
    rgba = img.convert("RGBA")
    rim_px = int(puppet_cfg.get("rim_px", 5))
    rim_color = tuple(puppet_cfg.get("rim_color", [238, 229, 208, 255]))
    shadow_blur = int(puppet_cfg.get("shadow_blur", 14))
    sx, sy = puppet_cfg.get("shadow_offset", [6, 10])
    shadow_color = tuple(puppet_cfg.get("shadow_color", [12, 10, 8, 135]))

    margin = rim_px + shadow_blur * 2 + max(abs(int(sx)), abs(int(sy))) + 4
    w, h = rgba.size
    canvas_w, canvas_h = w + margin * 2, h + margin * 2

    padded = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    padded.paste(rgba, (margin, margin))
    alpha = padded.getchannel("A")

    # Dilate alpha for paper rim
    rim_mask = alpha
    if rim_px > 0:
        k = rim_px * 2 + 1
        rim_mask = alpha.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.GaussianBlur(0.8))

    # Build drop shadow from rim_mask
    shadow_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    if shadow_blur > 0 or sx or sy:
        sh_alpha = rim_mask.filter(ImageFilter.GaussianBlur(shadow_blur))
        sh_arr = np.array(sh_alpha, dtype=np.float32) * (shadow_color[3] / 255.0)
        sh_solid = Image.new("RGBA", (canvas_w, canvas_h), (shadow_color[0], shadow_color[1], shadow_color[2], 255))
        sh_solid.putalpha(Image.fromarray(np.clip(sh_arr, 0, 255).astype(np.uint8)))
        shadow_layer.paste(sh_solid, (int(sx), int(sy)), sh_solid)

    # Build rim layer
    rim_layer = Image.new("RGBA", (canvas_w, canvas_h), (rim_color[0], rim_color[1], rim_color[2], 255))
    rim_arr = np.array(rim_mask, dtype=np.float32) * (rim_color[3] / 255.0)
    rim_layer.putalpha(Image.fromarray(np.clip(rim_arr, 0, 255).astype(np.uint8)))

    out = Image.alpha_composite(shadow_layer, rim_layer)
    out = Image.alpha_composite(out, padded)
    return out


def op_grade(img: Image.Image, brightness: float = 1.0, contrast: float = 1.0, saturation: float = 1.0) -> Image.Image:
    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    rgb = rgba.convert("RGB")
    if brightness != 1.0:
        rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
    if contrast != 1.0:
        rgb = ImageEnhance.Contrast(rgb).enhance(contrast)
    if saturation != 1.0:
        rgb = ImageEnhance.Color(rgb).enhance(saturation)
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def make_checkerboard_preview(image_paths: list[Path], out_path: Path, cell: int = 420) -> None:
    """Create a checkerboard contact sheet to inspect alpha cutouts visually."""
    cols = min(4, max(1, len(image_paths)))
    rows = (len(image_paths) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * cell), (180, 180, 180))
    draw = ImageDraw.Draw(sheet)
    sq = 20
    for y in range(0, sheet.height, sq):
        for x in range(0, sheet.width, sq):
            color = (210, 210, 210) if ((x // sq + y // sq) % 2 == 0) else (150, 150, 150)
            draw.rectangle([x, y, x + sq - 1, y + sq - 1], fill=color)

    for idx, p in enumerate(image_paths):
        im = Image.open(p).convert("RGBA")
        im.thumbnail((cell - 24, cell - 46), Image.Resampling.LANCZOS)
        r = idx // cols
        c = idx % cols
        ox = c * cell + (cell - im.width) // 2
        oy = r * cell + (cell - 30 - im.height) // 2
        sheet.paste(im, (ox, oy), im)
        draw.rectangle([c * cell, (r + 1) * cell - 28, (c + 1) * cell, (r + 1) * cell], fill=(24, 24, 28))
        draw.text((c * cell + 10, (r + 1) * cell - 22), p.name, fill=(240, 240, 240))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)


def run_prep_config(prep_path: Path, out_dir: Path, style_key: str) -> dict:
    cfg = json.loads(prep_path.read_text(encoding="utf-8"))
    base_dir = prep_path.parent.resolve()
    style = load_style(cfg.get("style", style_key))
    out_dir.mkdir(parents=True, exist_ok=True)

    manifest = {"style": cfg.get("style", style_key), "images": {}}

    for item in cfg.get("items", []):
        name = item["name"]
        src = Path(item["src"])
        if not src.is_absolute():
            src = (base_dir / src).resolve()
        if not src.exists():
            raise FileNotFoundError(f"Source image not found: {src}")

        img = Image.open(src).convert("RGBA")
        ops = item.get("ops", [])
        meta: dict = {"src": str(src), "ops": [o["op"] if isinstance(o, dict) else o for o in ops]}
        split_outputs: list[Image.Image] | None = None

        for step in ops:
            op_name = step["op"] if isinstance(step, dict) else step
            params = step if isinstance(step, dict) else {}
            if op_name == "unwhite":
                img = op_unwhite(
                    img,
                    threshold=int(params.get("threshold", 28)),
                    feather=int(params.get("feather", 12)),
                    sample_border=bool(params.get("sample_border", True)),
                    remove_holes=bool(params.get("remove_holes", False)),
                    min_hole_area=int(params.get("min_hole_area", 600)),
                )
            elif op_name == "lumakey":
                img = op_lumakey(
                    img,
                    white_point=int(params.get("white_point", 235)),
                    black_point=int(params.get("black_point", 40)),
                )
            elif op_name == "despeckle":
                img = op_despeckle(
                    img,
                    min_area=int(params.get("min_area", 800)),
                    alpha_threshold=int(params.get("alpha_threshold", 12)),
                    harden=int(params.get("harden", 0)),
                )
            elif op_name == "inset":
                img = op_inset(img, px=int(params.get("px", 8)))
            elif op_name == "level":
                img = op_level(img, edge=str(params.get("edge", "top")))
            elif op_name == "loop":
                img = op_loop(img, overlap_px=int(params.get("overlap_px", 240)))
            elif op_name == "grade":
                img = op_grade(
                    img,
                    brightness=float(params.get("brightness", 1.0)),
                    contrast=float(params.get("contrast", 1.0)),
                    saturation=float(params.get("saturation", 1.0)),
                )
            elif op_name == "puppet":
                p_cfg = dict(style.get("puppet", {}))
                p_cfg.update({k: v for k, v in params.items() if k != "op"})
                img = op_puppet(img, p_cfg)
            elif op_name == "trim":
                img, trim_meta = op_trim(img, pad=int(params.get("pad", 4)))
                meta.update(trim_meta)
            elif op_name == "split":
                split_outputs = op_split(
                    img,
                    min_width=int(params.get("min_width", 16)),
                    pad=int(params.get("pad", 4)),
                )
            else:
                raise ValueError(f"Unknown prep op: {op_name!r}")

        if split_outputs is not None:
            saved_files = []
            for idx, sub in enumerate(split_outputs):
                sub_name = f"{name}_{idx}.png"
                sub_path = out_dir / sub_name
                sub.save(sub_path)
                saved_files.append(sub_name)
                manifest["images"][f"{name}_{idx}"] = {
                    "file": sub_name,
                    "size": [sub.width, sub.height],
                }
            meta["sprites"] = saved_files
            manifest["images"][name] = meta
        else:
            out_name = f"{name}.png"
            out_file = out_dir / out_name
            img.save(out_file)
            meta["file"] = out_name
            meta["size"] = [img.width, img.height]
            alpha_min = int(np.array(img.getchannel("A")).min())
            meta["has_alpha"] = alpha_min < 255
            manifest["images"][name] = meta

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Post-process still images for cola-audio-drama.")
    parser.add_argument("prep_json", nargs="?", type=Path, help="Path to tools/prep.json")
    parser.add_argument("--out-dir", type=Path, default=Path("assets/img"))
    parser.add_argument("--style", default="copperplate")
    parser.add_argument("--preview", nargs="+", type=Path, default=None, help="Generate checkerboard alpha preview")
    parser.add_argument("-o", "--preview-out", type=Path, default=Path("review/alpha-preview.png"))
    args = parser.parse_args()

    if args.preview:
        make_checkerboard_preview(args.preview, args.preview_out)
        print(f"Saved alpha preview to: {args.preview_out}")
        return 0

    if not args.prep_json:
        raise SystemExit("Provide prep.json or --preview <images...>")

    manifest = run_prep_config(args.prep_json, args.out_dir, args.style)
    print(json.dumps({"out_dir": str(args.out_dir), "count": len(manifest["images"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
