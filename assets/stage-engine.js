/**
 * Cola Audio Drama Deterministic Stage Engine (1920x1080)
 *
 * Contract:
 *   Every visual state is a pure function of timeline time `t` (in seconds).
 *   No Math.random(), no Date.now(), no setInterval/CSS keyframe loops for animation.
 *   Exposes `window.__STAGE__ = { duration, fps, renderAt(t), getInfo() }` for headless CDP rendering.
 */
(function (global) {
  "use strict";

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function invLerp(a, b, v) {
    if (b === a) return 0;
    return clamp((v - a) / (b - a), 0, 1);
  }

  function smoothstep(edge0, edge1, x) {
    const t = invLerp(edge0, edge1, x);
    return t * t * (3 - 2 * t);
  }

  const EASINGS = {
    linear: (x) => x,
    "power1.in": (x) => x * x,
    "power1.out": (x) => 1 - (1 - x) * (1 - x),
    "power1.inOut": (x) => (x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2),
    "power2.in": (x) => x * x,
    "power2.out": (x) => 1 - (1 - x) * (1 - x),
    "power2.inOut": (x) => (x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2),
    "power3.in": (x) => x * x * x,
    "power3.out": (x) => 1 - Math.pow(1 - x, 3),
    "power3.inOut": (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2),
    "back.out": (x) => {
      const c1 = 1.70158;
      const c3 = c1 + 1;
      return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
    },
    "sine.inOut": (x) => -(Math.cos(Math.PI * x) - 1) / 2,
  };

  function ease(name, x) {
    const fn = EASINGS[name] || EASINGS.linear;
    return fn(clamp(x, 0, 1));
  }

  /**
   * Keyframe interpolator.
   * keys: Array of [time, value, optionalEaseFromPrev]
   */
  function kf(t, keys) {
    if (!keys || keys.length === 0) return 0;
    if (t <= keys[0][0]) return keys[0][1];
    const last = keys[keys.length - 1];
    if (t >= last[0]) return last[1];
    for (let i = 0; i < keys.length - 1; i++) {
      const [t0, v0] = keys[i];
      const [t1, v1, easeName] = keys[i + 1];
      if (t >= t0 && t <= t1) {
        const u = t1 === t0 ? 1 : (t - t0) / (t1 - t0);
        return lerp(v0, v1, ease(easeName || "linear", u));
      }
    }
    return last[1];
  }

  /** Seeded PRNG (mulberry32) */
  function mulberry32(seed) {
    let a = seed >>> 0;
    return function () {
      a |= 0;
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /** Deterministic pseudo-random in [0, 1) for (seed, index) */
  function rnd(seed, index) {
    let h = (seed ^ Math.imul((index | 0) + 1, 0x9e3779b1)) >>> 0;
    h = Math.imul(h ^ (h >>> 16), 0x85ebca6b) >>> 0;
    h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35) >>> 0;
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }

  /** Smooth 1D value noise in [-1, 1] */
  function noise1(x, seed) {
    const s = seed || 1337;
    const i = Math.floor(x);
    const f = x - i;
    const u = f * f * (3 - 2 * f);
    const a = rnd(s, i) * 2 - 1;
    const b = rnd(s, i + 1) * 2 - 1;
    return lerp(a, b, u);
  }

  /**
   * Deterministic damped impact shake.
   * Returns { x, y, rot } at time t for an impulse starting at t0.
   */
  function shake(t, t0, amp, decay, seed) {
    const dt = t - t0;
    if (dt < 0 || dt > 3.0) return { x: 0, y: 0, rot: 0 };
    const env = Math.exp(-dt * (decay || 8.0)) * (amp || 12);
    const s = seed || 71;
    return {
      x: Math.sin(dt * 47.0 + s) * env,
      y: Math.cos(dt * 53.0 + s * 1.7) * env * 0.75,
      rot: Math.sin(dt * 39.0 + s * 2.3) * env * 0.04,
    };
  }

  /**
   * Integrate a piecewise-linear rate function rateKeys = [[t0, r0], [t1, r1], ...]
   * from 0 to t. Essential for continuous walk cycles & scrolling when speed changes.
   */
  function integrate(t, rateKeys) {
    if (!rateKeys || rateKeys.length === 0 || t <= 0) return 0;
    let total = 0;
    let prevT = 0;
    let prevR = rateKeys[0][1];
    for (let i = 0; i < rateKeys.length; i++) {
      const [kt, kr] = rateKeys[i];
      if (kt <= prevT) {
        prevR = kr;
        continue;
      }
      if (t <= kt) {
        const u = (t - prevT) / (kt - prevT);
        const rAtT = lerp(prevR, kr, u);
        total += 0.5 * (prevR + rAtT) * (t - prevT);
        return total;
      }
      total += 0.5 * (prevR + kr) * (kt - prevT);
      prevT = kt;
      prevR = kr;
    }
    if (t > prevT) {
      total += prevR * (t - prevT);
    }
    return total;
  }

  /**
   * Compute paper-puppet walk bob & rock from integrated step rate.
   */
  function computeWalkCycle(t, rateKeys, opts) {
    const o = opts || {};
    const bobAmp = o.bobAmp ?? 12;
    const rockDeg = o.rockDeg ?? 2.4;
    const phase = integrate(t, rateKeys);
    const stepFrac = phase - Math.floor(phase);
    const bob = -Math.abs(Math.sin(phase * Math.PI)) * bobAmp;
    const rock = Math.sin(phase * Math.PI) * rockDeg;
    return {
      phase,
      stepIndex: Math.floor(phase),
      stepFrac,
      y: bob,
      rot: rock,
    };
  }

  /**
   * Compute pose-swap anticipation -> swap -> overshoot -> settle transform.
   */
  function computePoseSwap(t, swapTime, opts) {
    const o = opts || {};
    const antic = o.antic ?? 0.09;
    const settle = o.settle ?? 0.22;
    const dt = t - swapTime;
    if (dt < -antic || dt > settle) {
      return { scaleX: 1, scaleY: 1, rot: 0, swapped: dt >= 0 };
    }
    if (dt < 0) {
      const u = (dt + antic) / antic;
      const e = ease("power2.in", u);
      return {
        scaleX: lerp(1, 1.05, e),
        scaleY: lerp(1, 0.94, e),
        rot: lerp(0, -1.8, e),
        swapped: false,
      };
    }
    const u = dt / settle;
    const over = Math.sin(u * Math.PI) * Math.exp(-u * 2.5);
    return {
      scaleX: 1 - over * 0.06,
      scaleY: 1 + over * 0.07,
      rot: over * 2.2,
      swapped: true,
    };
  }

  /**
   * Deterministic gravity drop + squash + bounce physics for a dropped prop.
   */
  function computeDropPhysics(t, dropTime, opts) {
    const o = opts || {};
    const startY = o.startY ?? 0;
    const floorY = o.floorY ?? 260;
    const gravity = o.gravity ?? 1800;
    const bounce = o.bounce ?? 0.36;
    const dt = t - dropTime;
    if (dt <= 0) {
      return { y: startY, rot: 0, scaleX: 1, scaleY: 1, landed: false, impacts: 0 };
    }
    const fallDist = Math.max(1, floorY - startY);
    const tHit1 = Math.sqrt((2 * fallDist) / gravity);
    if (dt < tHit1) {
      const y = startY + 0.5 * gravity * dt * dt;
      return { y, rot: dt * 28, scaleX: 0.97, scaleY: 1.04, landed: false, impacts: 0 };
    }
    const v1 = gravity * tHit1 * bounce;
    const tBounce1 = (2 * v1) / gravity;
    const dt1 = dt - tHit1;
    if (dt1 < tBounce1) {
      const squash = dt1 < 0.08 ? Math.sin((dt1 / 0.08) * Math.PI) : 0;
      const y = floorY - Math.max(0, v1 * dt1 - 0.5 * gravity * dt1 * dt1);
      return {
        y,
        rot: tHit1 * 28 + dt1 * 45,
        scaleX: 1 + squash * 0.16,
        scaleY: 1 - squash * 0.16,
        landed: true,
        impacts: 1,
      };
    }
    const dt2 = dt1 - tBounce1;
    const settleSquash = dt2 < 0.1 ? Math.sin((dt2 / 0.1) * Math.PI) * 0.08 : 0;
    return {
      y: floorY,
      rot: lerp(tHit1 * 28 + tBounce1 * 45, o.restRot ?? 24, smoothstep(0, 0.18, dt2)),
      scaleX: 1 + settleSquash,
      scaleY: 1 - settleSquash,
      landed: true,
      impacts: 2,
    };
  }

  /**
   * Paint a seamless drifting mist / fog strip once onto a canvas at init time.
   */
  function paintMistCanvas(canvas, seed, opts) {
    const o = opts || {};
    const w = (canvas.width = o.width || 2400);
    const h = (canvas.height = o.height || 420);
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, w, h);
    const color = o.color || "220, 214, 198";
    const blobs = o.blobs || 34;
    const prng = mulberry32(seed || 404);
    for (let i = 0; i < blobs; i++) {
      const cx = prng() * w;
      const cy = h * (0.28 + prng() * 0.62);
      const rx = 180 + prng() * 340;
      const ry = 50 + prng() * 110;
      const alpha = (o.alpha || 0.08) * (0.5 + prng() * 0.8);
      for (const offset of [-w, 0, w]) {
        ctx.save();
        ctx.translate(cx + offset, cy);
        ctx.scale(1, ry / rx);
        const grad = ctx.createRadialGradient(0, 0, 10, 0, 0, rx);
        grad.addColorStop(0, `rgba(${color}, ${alpha})`);
        grad.addColorStop(1, `rgba(${color}, 0)`);
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.arc(0, 0, rx, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
    }
  }

  /**
   * Main Stage Controller driving scenes, cover frame, captions, cues, setting cards, and HUD.
   */
  class StageApp {
    constructor(config) {
      this.config = config || {};
      this.timing = config.timing || { duration: 10, lines: [], cues: [], cards: [], anchors: {} };
      this.drama = config.drama || { title: "", subtitle: "", scenes: [] };
      this.manifest = config.manifest || { images: {} };
      this.style = config.style || {};
      this.fps = config.fps || 30;
      this.duration = Number(this.timing.duration || this.drama.duration || 10);
      this.coverHold = config.coverHold ?? 0.55;
      this.scenes = new Map();
      this.activeSceneId = null;

      const params = new URLSearchParams(global.location.search);
      this.exportMode = params.get("export") === "1";
      this.showCaptions = params.get("sub") !== "0";
      this.showPromptOverlay = params.get("prompt") !== "0";
      this.initialT = params.has("t") ? parseFloat(params.get("t")) || 0 : 0;

      this._applyTheme();
      this._bindDOM();
      this._buildCover();
      this._buildHud();
    }

    _applyTheme() {
      const p = (this.style && this.style.palette) || {};
      const root = document.documentElement.style;
      const map = {
        "--stage-bg": p.stage_bg || "#11100e",
        "--caption-bg": p.caption_bg || "rgba(17, 15, 13, 0.86)",
        "--caption-text": p.caption_text || "#efe7d4",
        "--caption-border": p.caption_border || "rgba(209, 186, 140, 0.34)",
        "--role-bg": p.role_bg || "#c89f5d",
        "--role-text": p.role_text || "#17130e",
        "--direction-text": p.direction_text || "#cbbca0",
        "--cue-bg": p.cue_bg || "rgba(22, 19, 15, 0.84)",
        "--cue-text": p.cue_text || "#e4c98b",
        "--card-bg": p.card_bg || "rgba(23, 20, 16, 0.88)",
        "--card-text": p.card_text || "#e8dfc9",
        "--accent": p.accent || "#c89f5d",
        "--progress": p.progress || "#d1aa67",
      };
      for (const [k, v] of Object.entries(map)) {
        root.setProperty(k, v);
      }
    }

    _bindDOM() {
      this.elStage = document.getElementById("stage");
      this.elScenes = document.getElementById("scenes-root");
      this.elCover = document.getElementById("cover-layer");
      this.elCaptionWrap = document.getElementById("caption-layer");
      this.elRoleChip = document.getElementById("role-chip");
      this.elDirection = document.getElementById("direction-label");
      this.elCaptionText = document.getElementById("caption-text");
      this.elCueBox = document.getElementById("cue-box");
      this.elCueText = document.getElementById("cue-text");
      this.elCardBox = document.getElementById("card-box");
      this.elCardTitle = document.getElementById("card-title");
      this.elCardBody = document.getElementById("card-body");
      this.elProgress = document.getElementById("progress-fill");
      this.elFlash = document.getElementById("transition-flash");
      this.elHud = document.getElementById("preview-hud");
    }

    _buildCover() {
      if (!this.elCover) return;
      const titleEl = this.elCover.querySelector(".cover-title");
      const subEl = this.elCover.querySelector(".cover-subtitle");
      const bgEl = this.elCover.querySelector(".cover-bg");
      if (titleEl) titleEl.textContent = this.drama.title || "广播漫剧";
      if (subEl) subEl.textContent = this.drama.subtitle || "";
      if (bgEl && this.drama.coverImage) {
        bgEl.style.backgroundImage = `url("${this.drama.coverImage}")`;
      }
    }

    _buildHud() {
      if (!this.elHud) return;
      if (this.exportMode) {
        this.elHud.style.display = "none";
        document.body.classList.add("export-mode");
        return;
      }
      const playBtn = document.getElementById("hud-play");
      const slider = document.getElementById("hud-slider");
      const timeLabel = document.getElementById("hud-time");
      const subToggle = document.getElementById("hud-sub");
      const promptToggle = document.getElementById("hud-prompt");
      const audioInput = document.getElementById("hud-audio-file");
      const audioEl = document.getElementById("preview-audio");

      if (slider) {
        slider.max = String(this.duration);
        slider.step = "0.033";
        slider.value = String(this.initialT);
      }

      let playing = false;
      let currentT = this.initialT;
      let lastWall = 0;

      const updateHud = (t) => {
        if (slider) slider.value = String(t);
        if (timeLabel) timeLabel.textContent = `${t.toFixed(2)}s / ${this.duration.toFixed(2)}s`;
      };

      const tick = (now) => {
        if (!playing) return;
        if (audioEl && audioEl.src && !audioEl.paused) {
          currentT = audioEl.currentTime;
        } else {
          const dt = lastWall ? (now - lastWall) / 1000 : 0;
          currentT += dt;
        }
        lastWall = now;
        if (currentT >= this.duration) {
          currentT = this.duration;
          playing = false;
          if (playBtn) playBtn.textContent = "播放";
          if (audioEl && !audioEl.paused) audioEl.pause();
        }
        this.renderAt(currentT);
        updateHud(currentT);
        if (playing) requestAnimationFrame(tick);
      };

      if (playBtn) {
        playBtn.addEventListener("click", () => {
          playing = !playing;
          playBtn.textContent = playing ? "暂停" : "播放";
          if (playing) {
            if (currentT >= this.duration - 0.05) currentT = 0;
            lastWall = performance.now();
            if (audioEl && audioEl.src) {
              audioEl.currentTime = currentT;
              audioEl.play().catch(() => {});
            }
            requestAnimationFrame(tick);
          } else if (audioEl && !audioEl.paused) {
            audioEl.pause();
          }
        });
      }

      if (slider) {
        slider.addEventListener("input", () => {
          currentT = parseFloat(slider.value) || 0;
          if (audioEl && audioEl.src) audioEl.currentTime = currentT;
          this.renderAt(currentT);
          updateHud(currentT);
        });
      }

      if (subToggle) {
        subToggle.checked = this.showCaptions;
        subToggle.addEventListener("change", () => {
          this.showCaptions = subToggle.checked;
          this.renderAt(currentT);
        });
      }

      if (promptToggle) {
        promptToggle.checked = this.showPromptOverlay;
        promptToggle.addEventListener("change", () => {
          this.showPromptOverlay = promptToggle.checked;
          this.renderAt(currentT);
        });
      }

      if (audioInput && audioEl) {
        audioInput.addEventListener("change", () => {
          const file = audioInput.files && audioInput.files[0];
          if (!file) return;
          audioEl.src = URL.createObjectURL(file);
        });
      }

      if (this.drama.audioSrc && audioEl) {
        audioEl.src = this.drama.audioSrc;
      }

      const fitViewport = () => {
        if (!this.elStage || this.exportMode) return;
        const scale = Math.min(window.innerWidth / 1920, (window.innerHeight - 64) / 1080, 1);
        this.elStage.style.transform = `scale(${scale})`;
      };
      window.addEventListener("resize", fitViewport);
      fitViewport();
      updateHud(this.initialT);
    }

    registerScene(sceneDef, handlers) {
      const host = document.createElement("section");
      host.className = "scene-host";
      host.dataset.sceneId = sceneDef.id;
      this.elScenes.appendChild(host);
      const entry = {
        def: sceneDef,
        host,
        handlers,
        initialized: false,
      };
      if (handlers && typeof handlers.init === "function") {
        handlers.init(host, {
          stage: this,
          scene: sceneDef,
          SYNC: this.timing.anchors || {},
          manifest: this.manifest,
          style: this.style,
        });
        entry.initialized = true;
      }
      this.scenes.set(sceneDef.id, entry);
      return entry;
    }

    /**
     * Built-in default scene renderer when a scene uses declarative drama.json config
     * (backgrounds, parallax layers, character poses, inserts, fog/vignette).
     */
    registerDeclarativeScene(sceneDef) {
      let mistCanvas = null;
      let mistEl = null;
      let bgEl = null;
      let midEls = [];
      let actorImg = null;
      let actorBox = null;
      let insertWrap = null;
      let insertImg = null;
      let vignetteEl = null;

      return this.registerScene(sceneDef, {
        init: (host, ctx) => {
          host.innerHTML = "";
          host.style.background = sceneDef.bgColor || "var(--stage-bg)";

          if (sceneDef.background) {
            bgEl = document.createElement("img");
            bgEl.className = "layer-bg";
            bgEl.src = sceneDef.background;
            host.appendChild(bgEl);
          }

          midEls = (sceneDef.layers || []).map((layer) => {
            const img = document.createElement("img");
            img.className = "layer-mid";
            img.src = layer.src;
            img.style.zIndex = String(layer.z ?? 5);
            host.appendChild(img);
            return { el: img, cfg: layer };
          });

          if (sceneDef.actor || (sceneDef.poses && sceneDef.poses.length)) {
            actorBox = document.createElement("div");
            actorBox.className = "actor-anchor";
            actorBox.style.left = `${sceneDef.actorX ?? 960}px`;
            actorBox.style.bottom = `${sceneDef.actorBottom ?? 150}px`;
            actorImg = document.createElement("img");
            actorImg.className = "actor-img";
            actorImg.src = sceneDef.actor || sceneDef.poses[0].src;
            actorBox.appendChild(actorImg);
            host.appendChild(actorBox);
          }

          if (sceneDef.mist) {
            mistEl = document.createElement("div");
            mistEl.className = "layer-mist";
            mistCanvas = document.createElement("canvas");
            paintMistCanvas(mistCanvas, sceneDef.mistSeed || 101, {
              color: sceneDef.mistColor || "220, 214, 198",
              alpha: sceneDef.mistAlpha ?? 0.14,
            });
            mistEl.appendChild(mistCanvas);
            host.appendChild(mistEl);
          }

          if (sceneDef.inserts && sceneDef.inserts.length) {
            insertWrap = document.createElement("div");
            insertWrap.className = "insert-overlay";
            insertImg = document.createElement("img");
            insertImg.className = "insert-img";
            insertWrap.appendChild(insertImg);
            host.appendChild(insertWrap);
          }

          vignetteEl = document.createElement("div");
          vignetteEl.className = "layer-vignette";
          host.appendChild(vignetteEl);
        },
        render: (t, localT, host) => {
          const dur = Math.max(0.1, sceneDef.end - sceneDef.start);
          const u = clamp(localT / dur, 0, 1);

          if (bgEl) {
            const zoom = lerp(sceneDef.zoomStart ?? 1.0, sceneDef.zoomEnd ?? 1.07, u);
            const panX = lerp(sceneDef.panStartX ?? 0, sceneDef.panEndX ?? -28, u);
            bgEl.style.transform = `translate3d(${panX.toFixed(2)}px, 0, 0) scale(${zoom.toFixed(4)})`;
          }

          for (const item of midEls) {
            const speed = item.cfg.speed ?? -24;
            const x = (item.cfg.x ?? 0) + localT * speed;
            const y = item.cfg.y ?? 0;
            const sc = item.cfg.scale ?? 1;
            item.el.style.transform = `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0) scale(${sc})`;
          }

          if (actorBox && actorImg) {
            let activeSrc = sceneDef.actor || (sceneDef.poses && sceneDef.poses[0].src) || "";
            let swapTransform = { scaleX: 1, scaleY: 1, rot: 0 };
            if (sceneDef.poses && sceneDef.poses.length) {
              for (const p of sceneDef.poses) {
                if (t >= p.at) {
                  activeSrc = p.src;
                  swapTransform = computePoseSwap(t, p.at);
                }
              }
            }
            if (actorImg.getAttribute("src") !== activeSrc && activeSrc) {
              actorImg.setAttribute("src", activeSrc);
            }
            const walk = sceneDef.walkRate
              ? computeWalkCycle(localT, [[0, sceneDef.walkRate]], { bobAmp: 10, rockDeg: 2.0 })
              : { y: Math.sin(localT * 1.6) * 3, rot: Math.sin(localT * 0.9) * 0.6 };
            const rot = walk.rot + swapTransform.rot;
            actorBox.style.transform = `translate3d(-50%, ${walk.y.toFixed(2)}px, 0) scale(${swapTransform.scaleX.toFixed(4)}, ${swapTransform.scaleY.toFixed(4)}) rotate(${rot.toFixed(2)}deg)`;
          }

          if (mistEl) {
            const mx = -((localT * 28) % 1200);
            const mistOpacity = sceneDef.mistOpacity ?? 0.65;
            mistEl.style.opacity = String(mistOpacity);
            mistEl.style.transform = `translate3d(${mx.toFixed(2)}px, 0, 0)`;
          }

          if (insertWrap && insertImg && sceneDef.inserts) {
            let activeInsert = null;
            for (const ins of sceneDef.inserts) {
              if (t >= ins.start && t <= ins.end) {
                activeInsert = ins;
                break;
              }
            }
            if (activeInsert) {
              const iu = invLerp(activeInsert.start, activeInsert.end, t);
              const fadeIn = smoothstep(activeInsert.start, activeInsert.start + 0.22, t);
              const fadeOut = 1 - smoothstep(activeInsert.end - 0.22, activeInsert.end, t);
              insertWrap.style.opacity = String(Math.min(fadeIn, fadeOut));
              if (insertImg.getAttribute("src") !== activeInsert.src) {
                insertImg.setAttribute("src", activeInsert.src);
              }
              const iz = lerp(1.02, 1.09, iu);
              insertImg.style.transform = `scale(${iz.toFixed(4)})`;
            } else {
              insertWrap.style.opacity = "0";
            }
          }

          if (vignetteEl) {
            const v = 0.55 + 0.08 * Math.sin(localT * 1.4);
            vignetteEl.style.opacity = v.toFixed(3);
          }
        },
      });
    }

    _renderCover(t) {
      if (!this.elCover) return;
      const hold = this.coverHold;
      const fadeEnd = hold + 0.65;
      if (t <= hold) {
        this.elCover.style.opacity = "1";
        this.elCover.style.visibility = "visible";
      } else if (t < fadeEnd) {
        const u = (t - hold) / (fadeEnd - hold);
        this.elCover.style.opacity = String(1 - ease("power2.out", u));
        this.elCover.style.visibility = "visible";
      } else {
        this.elCover.style.opacity = "0";
        this.elCover.style.visibility = "hidden";
      }
      if (this.elFlash) {
        const flashPeak = hold + 0.12;
        const dist = Math.abs(t - flashPeak);
        const f = dist < 0.26 ? (1 - dist / 0.26) * 0.42 : 0;
        this.elFlash.style.opacity = f.toFixed(3);
      }
    }

    _renderOverlays(t) {
      // Progress bar
      if (this.elProgress) {
        const pct = clamp(t / Math.max(0.01, this.duration), 0, 1) * 100;
        this.elProgress.style.width = `${pct.toFixed(3)}%`;
      }

      // Captions & role/direction chip
      const lines = this.timing.lines || [];
      let currentLine = null;
      for (let i = 0; i < lines.length; i++) {
        const ln = lines[i];
        if (t >= ln.start && t <= ln.end) {
          currentLine = ln;
          break;
        }
      }

      if (this.elCaptionWrap) {
        if (!this.showCaptions || !currentLine) {
          this.elCaptionWrap.style.opacity = "0";
        } else {
          const fadeIn = smoothstep(currentLine.start, currentLine.start + 0.1, t);
          const fadeOut = 1 - smoothstep(currentLine.end - 0.12, currentLine.end, t);
          this.elCaptionWrap.style.opacity = String(clamp(Math.min(fadeIn, fadeOut), 0, 1));
          if (this.elCaptionText) this.elCaptionText.textContent = currentLine.text || "";
          if (this.elRoleChip) {
            const showMeta = this.showPromptOverlay && currentLine.role;
            this.elRoleChip.style.display = showMeta ? "inline-flex" : "none";
            this.elRoleChip.textContent = currentLine.role || "";
          }
          if (this.elDirection) {
            const showDir = this.showPromptOverlay && currentLine.direction;
            this.elDirection.style.display = showDir ? "inline-flex" : "none";
            this.elDirection.textContent = currentLine.direction || "";
          }
        }
      }

      // Sound / ambience cues (top-left typewriter)
      const cues = this.timing.cues || [];
      let activeCue = null;
      for (let i = 0; i < cues.length; i++) {
        const c = cues[i];
        if (t >= c.start && t <= c.end) {
          activeCue = c;
          break;
        }
      }
      if (this.elCueBox && this.elCueText) {
        if (!this.showPromptOverlay || !activeCue) {
          this.elCueBox.style.opacity = "0";
        } else {
          const full = `[${activeCue.kind || "音效"}] ${activeCue.text || ""}`;
          const reveal = clamp((t - activeCue.start) / Math.min(0.65, Math.max(0.18, full.length * 0.025)), 0, 1);
          const chars = Math.max(1, Math.floor(full.length * reveal));
          const fadeOut = 1 - smoothstep(activeCue.end - 0.25, activeCue.end, t);
          this.elCueText.textContent = full.slice(0, chars);
          this.elCueBox.style.opacity = String(clamp(fadeOut, 0, 1));
        }
      }

      // Setting cards (top-right)
      const cards = this.timing.cards || [];
      let activeCard = null;
      for (let i = 0; i < cards.length; i++) {
        const c = cards[i];
        if (t >= c.start && t <= c.end) {
          activeCard = c;
          break;
        }
      }
      if (this.elCardBox && this.elCardTitle && this.elCardBody) {
        if (!this.showPromptOverlay || !activeCard) {
          this.elCardBox.style.opacity = "0";
          this.elCardBox.style.transform = "translate3d(24px, 0, 0)";
        } else {
          const enter = ease("power2.out", invLerp(activeCard.start, activeCard.start + 0.35, t));
          const exit = 1 - ease("power2.in", invLerp(activeCard.end - 0.35, activeCard.end, t));
          const alpha = Math.min(enter, exit);
          this.elCardTitle.textContent = activeCard.title || "设定";
          this.elCardBody.textContent = activeCard.body || "";
          this.elCardBox.style.opacity = String(clamp(alpha, 0, 1));
          this.elCardBox.style.transform = `translate3d(${((1 - enter) * 24).toFixed(2)}px, 0, 0)`;
        }
      }
    }

    renderAt(seconds) {
      const t = clamp(Number(seconds) || 0, 0, this.duration);
      this._renderCover(t);

      // Find active scene
      let activeEntry = null;
      for (const entry of this.scenes.values()) {
        const { start, end } = entry.def;
        if (t >= start && t <= end) {
          activeEntry = entry;
          break;
        }
      }
      if (!activeEntry && this.scenes.size > 0) {
        // Fallback to nearest scene
        const all = Array.from(this.scenes.values());
        activeEntry = t <= all[0].def.start ? all[0] : all[all.length - 1];
      }

      for (const entry of this.scenes.values()) {
        const isActive = entry === activeEntry;
        entry.host.style.display = isActive ? "block" : "none";
        if (isActive && entry.handlers && typeof entry.handlers.render === "function") {
          const localT = clamp(t - entry.def.start, 0, Math.max(0.01, entry.def.end - entry.def.start));
          entry.handlers.render(t, localT, entry.host);
        }
      }

      this._renderOverlays(t);
    }

    mount() {
      global.__STAGE__ = {
        duration: this.duration,
        fps: this.fps,
        renderAt: (t) => this.renderAt(t),
        getInfo: () => ({
          duration: this.duration,
          fps: this.fps,
          title: this.drama.title || "",
          scenes: Array.from(this.scenes.keys()),
          lines: (this.timing.lines || []).length,
        }),
      };
      this.renderAt(this.initialT);
    }
  }

  global.ColaStage = {
    clamp,
    lerp,
    invLerp,
    smoothstep,
    ease,
    kf,
    mulberry32,
    rnd,
    noise1,
    shake,
    integrate,
    computeWalkCycle,
    computePoseSwap,
    computeDropPhysics,
    paintMistCanvas,
    StageApp,
  };
})(window);
