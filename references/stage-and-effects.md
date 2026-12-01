# Declarative Stage Engine & Visual Effects Cookbook

## 1. Declarative-First Authoring (Recommended — Zero Custom JS!)

90% of audio-drama episodes need **zero custom JavaScript**. Put your scene choreography directly in `drama.json` and let `assets/stage-engine.js` render pure-`t`, pixel-deterministic motion automatically. This keeps output quality high even on fast/lightweight models (such as DeepSeek Flash).

### Supported Declarative Scene Fields (`drama.json` → `scenes[]`)

| Field | Type & Example | What It Renders |
| --- | --- | --- |
| `background` | `"../assets/img/bg_village.png"` | Full-bleed 16:9 backdrop with smooth camera zoom/pan |
| `camera` | `{ "mode": "push-in", "fromScale": 1.02, "toScale": 1.1, "shakes": [{"at": 14.2, "duration": 0.45, "amp": 16}] }` | `mode`: `push-in` / `pull-out` / `pan-left` / `pan-right` / `static`; `shakes[]` shakes the entire camera rig on thunder, slams, or punchlines |
| `layers` | `[{ "src": "../assets/img/fg_tree.png", "speed": -35, "z": 12 }]` | Scrolling parallax mid/foreground strips |
| `actors` | `[{ "id": "hero", "slot": "center", "bottom": 170, "maxHeight": 620, "motion": "breathe", "groundShadow": true, "poses": [{"at": 0, "src": "../assets/img/pose_a.png"}, {"at": 12.5, "src": "../assets/img/pose_b.png"}] }]` | Multi-character staging (`slot`: `"left"` = 520px, `"center"` = 960px, `"right"` = 1400px, or explicit `x`). Includes automatic soft ground shadows, entry/exit fades (`start`/`end`), `breathe` / `walk` / `idle` motion, `flipX`, and elastic pose swaps |
| `mist` | `true` (plus `mistColor`, `mistAlpha`, `mistOpacity`) | Seamless drifting ink/fog atmosphere band |
| `particles` | `"leaves"` or `{ "type": "embers", "count": 48, "opacity": 0.8 }` | Six pure-`t` deterministic Canvas presets: `leaves`, `snow`, `embers`, `rain`, `locusts`, `dust` |
| `inserts` | `[{ "start": 3.5, "end": 8.5, "src": "../assets/img/ins_scroll.png", "mode": "card", "position": "right" }]` | `mode: "fullscreen"` (full-frame zoom close-up) or `mode: "card"` (picture-in-picture). A card is deliberately small — `cardWidth` 720 / `cardHeight` 460 by default, `cardScrim` 0.22 over the frame — because it must leave the actors readable while it is up. Tune `cardWidth`, `cardHeight`, `cardScrim`, and `padding` per insert. |
| `flashes` | `[{ "at": 14.2, "duration": 0.28, "color": "#d94b38", "peakOpacity": 0.55 }]` | Beat flash overlays on dramatic turns or impacts |

See `examples/starter-ink-shadow/drama.json` for a complete multi-scene declarative example.

### Overlay Visibility (final-cut cleanliness)

By default a finished cut shows **only the subtitle** — role chips, director notes, SFX cue labels, and setting cards stay out of frame because they are production scaffolding, not story. A viewer should read the film, not the stage directions. Flip any of them on per project when the frame is deliberately a making-of:

| `drama.json` field | Default | Effect |
| --- | --- | --- |
| `showRoleChip` | `false` | The accent chip above the caption (`旁白`, `诸葛亮 · 儒雅青年`) |
| `showDirection` | `false` | The acting/delivery note next to the chip (`语调微沉`) |
| `showCues` | `false` | The top-left typewriter SFX cue (`[音效] 醒木一拍`) |
| `showCards` | `false` | The top-right setting card (ambience / music / cast notes) |

If the key is absent, the overlay is off. URL overrides still work for previewing: `?prompt=1` turns every overlay on at once, `?sub=0` hides subtitles.

The dialogue stays legible without a chip because each character has their own voice; adding a name badge to every line is a radio-drama convention that reads as UI, not as film.

---

## 2. Optional Custom Scenes (`window.CUSTOM_SCENES[sceneId]`)

Only write custom JavaScript in `stage/scenes.js` when a scene requires bespoke Canvas geometry, split screens, or interactive typography that goes beyond declarative `drama.json`.

### Hard Rules for Custom Scenes
- **Pure function of `t`**: Never use `Math.random()`, `setInterval`, CSS transitions, or `x += vx * dt`. Use `ColaStage.rnd(seed, i)`, `ColaStage.noise1(x, seed)`, and `ColaStage.kf(t, [...])`.
- **Exact global key**: Always register on **`window.CUSTOM_SCENES[sceneId]`** matching `drama.json`'s `scene.id` verbatim.

```js
(function () {
  "use strict";
  const C = window.ColaStage;
  window.CUSTOM_SCENES = window.CUSTOM_SCENES || {};

  window.CUSTOM_SCENES["scene-custom"] = {
    init(host) {
      host.innerHTML = `
        <img id="sc-bg" class="layer-bg" src="../assets/img/bg_main.png" />
      `;
    },
    render(t, localT) {
      const bg = document.getElementById("sc-bg");
      if (bg) bg.style.transform = `scale(${C.kf(localT, [[0, 1.02], [10, 1.09]]).toFixed(4)})`;
    },
  };
})();
```

---

## 3. Built-In Pre-Render Visual Guards (`scripts/render_video.py`)

Before encoding any MP4, `render_video.py` automatically runs `verify_stage_nonblank()` across multiple timeline checkpoints:
1. **DOM mount guard**: Confirms active `#scenes-root .scene-host` actually has mounted children (immediately catches misspelled `CUSTOM_SCENES` IDs).
2. **Broken image guard**: Checks every `<img>` with a non-empty `src` has `complete && naturalWidth > 0` (immediately catches typos in relative asset paths).
3. **Blank frame guard**: Measures brightness and pixel variance across the main stage band (top 72%) so black/empty renders abort in seconds instead of wasting minutes.
4. **Caption line guard**: Warns if any sampled subtitle exceeds 2 lines (use `--max-caption-chars 22` in `align_audio.py` or `mix_audio.py` to auto-split).
