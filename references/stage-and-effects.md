# Deterministic Stage & Visual Effects Cookbook

## Core Contract: Every Pixel Is a Pure Function of `t`

Headless rendering seeks `window.__STAGE__.renderAt(t)` frame by frame via Chrome DevTools Protocol. Any animation relying on CSS transitions, `setInterval`, `requestAnimationFrame` deltas, or `Math.random()` will drift, flicker, or fail the forward/reverse determinism check.

Rules:
- Never use `Math.random()`. Use `ColaStage.rnd(seed, index)` or `ColaStage.noise1(x, seed)`.
- Never accumulate `x += vx * dt`. Compute `x(t)` analytically or via `ColaStage.integrate(...)`.
- Register every custom scene on **`window.CUSTOM_SCENES[sceneId]`** — never invent another global name!

```js
(function () {
  "use strict";
  const C = window.ColaStage;
  window.CUSTOM_SCENES = window.CUSTOM_SCENES || {};

  window.CUSTOM_SCENES["scene-1"] = {
    init(host) {
      host.innerHTML = `
        <img id="s1-bg" class="layer-bg" src="../assets/img/bg_main.png" />
        <div id="s1-hero" class="actor-anchor" style="left:960px;bottom:195px;z-index:20;">
          <div style="position:absolute;left:50%;bottom:-14px;width:280px;height:40px;transform:translateX(-50%);
            background:radial-gradient(ellipse at center, rgba(10,10,12,0.72) 0%, rgba(10,10,12,0) 72%);"></div>
          <img class="actor-img" src="../assets/img/pose_hero.png" style="max-height:620px;position:relative;z-index:2;" />
        </div>
      `;
    },
    render(t, localT) {
      const bg = document.getElementById("s1-bg");
      const hero = document.getElementById("s1-hero");
      const zoom = C.kf(localT, [[0, 1.03], [12, 1.1]]);
      bg.style.transform = `scale(${zoom.toFixed(4)})`;
      const bob = Math.sin(t * 2.2) * 4;
      hero.style.transform = `translate3d(0, ${bob.toFixed(1)}px, 0)`;
    },
  };
})();
```

## Built-In Helpers (`window.ColaStage`)

| Helper | Signature | Purpose |
| --- | --- | --- |
| `kf` | `kf(t, [[t0, v0], [t1, v1], ...])` | Piecewise linear / eased keyframe interpolation |
| `clamp` / `lerp` / `smoothstep` | standard math | Bounded ramps and smooth fades |
| `rnd` | `rnd(seed, index)` | Deterministic `[0, 1)` PRNG for particles, rain, snow, embers |
| `noise1` | `noise1(x, seed)` | Smooth 1D value noise for lamp flicker, wind sway, camera drift |
| `shake` | `shake(t, impactT, duration, amp)` | Decaying `[dx, dy]` screen shake on thunder, slams, or punchlines |
| `computeWalkCycle` | `computeWalkCycle(t, speed, amp)` | Paper-puppet stride bob & slight sway |
| `computePoseSwap` | `computePoseSwap(t, swapT, dur)` | Elastic anticipation & settle when swapping cutout poses |

## Visual QA & Built-In Anti-Black-Frame Guard

`scripts/render_video.py` automatically runs `verify_stage_nonblank()` before encoding:
1. Checks that active scene hosts actually contain mounted DOM children (catching misspelled `CUSTOM_SCENES[sceneId]` immediately instead of burning a full render).
2. Measures mean brightness and pixel variance across the main stage band (top 72%, excluding subtitles) at 25%, 50%, and 78% of the timeline. If frames look blank/unmounted, rendering aborts immediately with diagnostic JSON.

Always run both checks before final rendering:
```bash
python3 scripts/render_video.py --project my-drama --snapshot-at 0,5,20,40 --snapshot-dir my-drama/review
python3 scripts/render_video.py --project my-drama --check-determinism 0.2,10,25,40
```

## Layout & Polish Rules

- **Ground every puppet**: Place a soft radial ground shadow ellipse under every standing character's feet so cutouts never look like floating stickers.
- **Keep subtitles crisp (1–2 lines)**: Split long narrator paragraphs in `tools/timing.json` into natural sentence beats so subtitles never crowd the bottom edge or cover faces.
- **Safe margins**: Keep caption bar at `bottom: 54px` (`left/right: 110px`), and keep banners/slips/cards inside `top >= 110px` and `bottom >= 230px`.
- **Frame 0 cover**: Put a subtle dark radial scrim behind cover typography so white titles read effortlessly over high-contrast artwork.
