# Art Direction, Seedream 5.5 Consistency, Local Prep & Cost Guardrails

## Shot Density Benchmark (3–5 Minute Episode)

Changing framing every **3–8 seconds** keeps a still-plus-code video feeling genuinely cinematic instead of like a slideshow.

| Asset category | Count (5 min) | Count (2 min) | Ratio | Notes |
|---|---:|---:|---|---|
| Character definition sheet | 1 per main role | 1 per main role | `3:2` | Front + side views on plain light solid background; t2i |
| Character poses (cutouts) | 4–8 per main role | 2–4 per main role | `3:4` or `1:1` | Must cover every prop state (holding, dropping, empty-handed, crouched) |
| Background plates | 1 per scene | 1 per scene | `16:9` | Full environment, no characters |
| Scrolling parallax strips | 2–3 per moving scene | 1–2 | `21:9` | Frontal elevation, uniform height, no vanishing point |
| Close-up inserts (plates) | 8–12 | 4–6 | `16:9` | Emotional faces, key objects, footsteps on counted steps |
| Foreground props (cutouts) | 2–4 | 1–2 | `9:16` / `21:9` | Streetlamps, crates, branches moving at 1.35–1.5× parallax |
| Sprite sheets | 1–2 | 0–1 | `21:9` | Separated repeated items (blisters, ink blots, leaves, sparks), split locally |
| Cover image | 1 | 1 | `16:9` | i2i referencing protagonist + setting + key object; used on frame 0 |

## Locking Character Consistency with `scripts/listenhub_image.py` (Seedream 5.5)

1. **Always append the exact style lock** (`prompt_lock_zh` or `prompt_lock_en` from `assets/styles.json`) to every prompt in the project. Never vary the style wording mid-project.
2. **Generate definition sheets first (t2i):**
   ```bash
   python3 scripts/listenhub_image.py generate \
     --prompt "<style_lock>, 纯浅米白平涂背景，人物正面与侧面全身定妆图，无投影，无文字" \
     --ratio 3:2 --size 2K --out raw/sheet-hero.png
   ```
   Describe face, age, hair, coat, collar, hat, and shoes explicitly on a plain flat off-white background.
3. **Pass the local sheet as reference (`--ref`, up to 10 refs):**
   ```bash
   python3 scripts/listenhub_image.py generate \
     --prompt "<style_lock>, 人物外貌、服装与参考图完全一致，全身站立，纯白背景，无文字" \
     --ref raw/sheet-hero.png \
     --ratio 3:4 --size 2K --out raw/pose-hero-stand.png
   ```
   `scripts/listenhub_image.py` automatically base64-encodes local image paths into `inlineData` (and uses `fileData` for `http(s)://` URLs), reusing your `LISTENHUB_API_KEY`.
5. **Compare background brightness to the costume before choosing an op.** A white-robed character on a white plate is the hardest case: the flood fill cannot separate cloth from paper and eats the garment, which shows up in the film as a robe you can see the scenery through and as a body cut in half at the waist. Ask the image model for a **flat neutral grey plate clearly darker than the costume** (`#8F8F8F` works well — say "纯中性中灰色背景，完全平涂，不画任何场景、阴影、渐变"), then cut with `unwhite` + `despeckle`. Regenerating on grey is faster and far more reliable than trying to rescue a white-on-white plate. Check every cutout on the checkerboard preview before choreography — a cutout that looks fine at 100 px falls apart at 640 px on a dark stage.
6. **Prevent prop-duplication errors:** If a character drops a bag or puts down a lantern, generate both a "holding prop" pose and an "empty-handed" pose, plus a separate cutout of the prop itself. Swap poses on the exact release frame.
5. **Estimate credits upfront:** Run `python3 scripts/listenhub_image.py estimate --size 2K` before large batches (`seedream-5-5`: 6 credits for 1K, 15 credits for 2K).

## Local Post-Processing Recipes (`tools/prep.json`)

Fix transparency, edges, tiling seams, and foot anchors locally with `scripts/prep_assets.py` instead of re-rolling images.

Example `tools/prep.json`:

```json
{
  "style": "copperplate",
  "items": [
    {
      "name": "bg_street",
      "src": "../raw/bg-street.png",
      "ops": [
        { "op": "grade", "contrast": 1.04, "saturation": 0.94 }
      ]
    },
    {
      "name": "char_kohler_walk",
      "src": "../raw/kohler-walk.png",
      "ops": [
        { "op": "unwhite", "threshold": 28, "feather": 12 },
        { "op": "trim", "pad": 6 },
        { "op": "puppet" },
        { "op": "trim", "pad": 4 }
      ]
    },
    {
      "name": "strip_road",
      "src": "../raw/road-strip.png",
      "ops": [
        { "op": "unwhite", "threshold": 30, "feather": 10 },
        { "op": "level", "edge": "top" },
        { "op": "loop", "overlap_px": 240 },
        { "op": "trim", "pad": 0 }
      ]
    },
    {
      "name": "ink_splats",
      "src": "../raw/ink-sheet.png",
      "ops": [
        { "op": "lumakey", "white_point": 230, "black_point": 45 },
        { "op": "split", "min_width": 20, "pad": 4 }
      ]
    }
  ]
}
```

### When to use which op
- **`inset`** — First step for AI-generated cutouts: `{ "op": "inset", "px": 20 }` trims a few px off every edge to drop generator border lines, thin frames, or corner seals that would otherwise pin the trim bounding box to the full canvas.
- **`unwhite`** — Default for i2i cutouts returned on solid white/parchment paper. Flood-fills only from image borders so white collars, eyeballs, or paper bags inside the silhouette never get punched through. Tune `threshold` (12–20 on a flat grey plate, 22–42 on white) if faint halos remain. Leave `remove_holes` off (the default) whenever the costume contains large white areas: hole removal treats an enclosed white garment as background and carves the actor open. Turn it on only for a deliberate gap that must stay transparent, such as the space between an arm and a staff.
- **`lumakey`** — Best for dark silhouettes, ink washes, or monochrome linework on white paper (`ink-shadow`, `woodcut`, `noir-manga`). Prefer it when the subject is uniformly dark and the paper is uniformly light; if the garment and the background sit at similar brightness, `unwhite` on a truly flat white plate is more reliable.
- **`despeckle`** — `{ "op": "despeckle", "min_area": 1200, "harden": 45 }` deletes stray alpha islands (faint paper noise, dust, watermark speckles) and hardens near-transparent haze. Without it a single surviving 2-px speck at the canvas edge inflates the `trim` bounding box, so a 400-px-tall character gets loaded as a 2000-px canvas and renders tiny.
- **`level` + `loop`** — Mandatory for scrolling road/building strips. First prompt Seedream for `正面平视横带，左右两端高度一致，无消失点`, then run `level` to flatten residual tilt and `loop` to cross-fade the seam seamlessly.
- **`puppet`** — Adds the chosen style preset's paper-cut rim border and soft drop shadow so every character cutout pops cleanly off dark backgrounds.
- **`trim`** — Removes excess margins and writes `foot_y`, `foot_x`, and `bottom_pad` into `assets/img/manifest.json` so pose swaps stay planted on the floor.
- **`--preview`** — Always inspect cutouts on a checkerboard contact sheet before assembling scenes:
  ```bash
  python3 scripts/prep_assets.py --preview assets/img/char_*.png assets/img/prop_*.png --preview-out review/alpha-check.png
  ```

## Why Stills + Code Motion Beats Pure Video Models on Cost & Control

- **Still-plus-code pipeline:** ListenHub SeedAudio 1.5 single-pass audio (30 credits/min) + ~15–35 `seedream-5-5` layered stills yields a full 1080p film where every beat, caption, pose swap, and camera move can be re-timed and re-rendered locally for free.
- **Full video-model generation:** Generating 3–5 minutes of continuous 1080p video clips costs orders of magnitude more credits, struggles to lock character continuity across 30+ cuts, and cannot easily adjust timing after generation.
