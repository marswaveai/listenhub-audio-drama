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
      // Overlay visibility. A finished film shows ONLY subtitles — role chips, director notes,
      // SFX cue labels and setting cards are production scaffolding, not story, so they are off
      // by default. Turn any of them on per project when the frame is meant to be a making-of.
      this.showRoleChip = this.drama.showRoleChip === true;
      this.showDirection = this.drama.showDirection === true;
      this.showCues = this.drama.showCues === true;
      this.showCards = this.drama.showCards === true;
      this.showHud = params.get("hud") !== "0";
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

    /**
     * Scene strip for review: one chip per scene, click to jump. Reviewing a film
     * shot by shot is what catches a figure in the wrong place; scrubbing a two
     * minute timeline to find the beat is not.
     */
    _buildSceneStrip() {
      const scenes = (this.drama && this.drama.scenes) || [];
      if (scenes.length < 2 || document.getElementById("scene-strip")) return;

      const strip = document.createElement("div");
      strip.id = "scene-strip";
      strip.style.cssText =
        "position:fixed;left:16px;right:16px;top:12px;z-index:999;display:flex;gap:8px;" +
        "flex-wrap:wrap;align-items:center;padding:8px 12px;border-radius:10px;" +
        "background:rgba(22,22,26,0.9);border:1px solid rgba(255,255,255,0.14);" +
        "font:12px/1 sans-serif;color:#eee;";

      const label = document.createElement("span");
      label.textContent = "场景";
      label.style.cssText = "opacity:0.6;margin-right:2px;";
      strip.appendChild(label);

      for (const scene of scenes) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.textContent = `${scene.title || scene.id}  ${Number(scene.start || 0).toFixed(1)}s`;
        btn.style.cssText =
          "padding:5px 10px;border-radius:6px;border:1px solid rgba(255,255,255,0.16);" +
          "background:rgba(255,255,255,0.06);color:#eee;cursor:pointer;font:inherit;";
        btn.addEventListener("click", () => {
          window.__PREVIEW_SEEK__?.(Number(scene.start || 0) + 0.35);
        });
        strip.appendChild(btn);
      }

      const hint = document.createElement("span");
      hint.textContent = "点场景跳转 · 空格播放 · ←/→ 微调";
      hint.style.cssText = "opacity:0.55;margin-left:auto;";
      strip.appendChild(hint);
      document.body.appendChild(strip);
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

      // HUD-less preview: the control bar disappears so the frame can be screen-recorded
      // cleanly; click the picture or press Space to play/pause.
      if (!this.showHud) {
        this.elHud.style.display = "none";
      } else {
        this._buildSceneStrip();
      }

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

      const togglePlay = () => {
        if (this.exportMode) return;
        playing = !playing;
        if (playBtn) playBtn.textContent = playing ? "暂停" : "播放";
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
      };

      if (playBtn) playBtn.addEventListener("click", togglePlay);

      // Lets the scene strip jump straight to a beat without fighting the ruler.
      window.__PREVIEW_SEEK__ = (t) => {
        currentT = Math.max(0, Math.min(this.duration, Number(t) || 0));
        if (audioEl && audioEl.src) audioEl.currentTime = currentT;
        this.renderAt(currentT);
        updateHud(currentT);
      };

      // Click the picture or hit Space to play/pause — this is what makes a HUD-less
      // stage recordable: hide the control bar, press record, then click once.
      if (!this.exportMode && !this.showHud) {
        if (this.elStage) {
          this.elStage.style.cursor = "pointer";
          this.elStage.addEventListener("click", (e) => {
            if (e.target.closest("#preview-hud")) return;
            togglePlay();
          });
        }
        document.addEventListener("keydown", (e) => {
          if (e.code === "Space" || e.key === " ") {
            e.preventDefault();
            togglePlay();
          } else if (e.key === "ArrowRight") {
            currentT = Math.min(this.duration, currentT + (e.shiftKey ? 1 : 0.2));
            if (audioEl && audioEl.src) audioEl.currentTime = currentT;
            this.renderAt(currentT);
            updateHud(currentT);
          } else if (e.key === "ArrowLeft") {
            currentT = Math.max(0, currentT - (e.shiftKey ? 1 : 0.2));
            if (audioEl && audioEl.src) audioEl.currentTime = currentT;
            this.renderAt(currentT);
            updateHud(currentT);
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

    _renderParticles(canvas, t, cfg) {
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);

      const spec = typeof cfg === "string" ? { type: cfg } : (cfg || {});
      const type = spec.type || "dust";
      const seed = spec.seed ?? 707;
      const defaultCounts = { leaves: 26, snow: 70, embers: 45, rain: 110, locusts: 65, dust: 40 };
      const count = Math.max(1, Math.min(240, spec.count ?? defaultCounts[type] ?? 40));
      const baseOpacity = spec.opacity ?? 0.78;

      ctx.save();
      for (let i = 0; i < count; i++) {
        const r0 = rnd(seed, i * 5 + 1);
        const r1 = rnd(seed, i * 5 + 2);
        const r2 = rnd(seed, i * 5 + 3);
        const r3 = rnd(seed, i * 5 + 4);
        const r4 = rnd(seed, i * 5 + 5);

        if (type === "leaves") {
          const vx = -110 - r2 * 130;
          const vy = 45 + r3 * 65;
          const x = ((r0 * w + t * vx) % (w + 160) + (w + 160)) % (w + 160) - 80;
          const y = ((r1 * h + t * vy + Math.sin(t * (1.4 + r4) + r0 * 6) * 28) % (h + 120) + (h + 120)) % (h + 120) - 60;
          const rot = t * (1.2 + r4 * 1.8) + r0 * Math.PI * 2;
          const sz = 10 + r2 * 14;
          ctx.save();
          ctx.translate(x, y);
          ctx.rotate(rot);
          ctx.fillStyle = spec.color || (r3 > 0.5 ? "rgba(182, 92, 46, 0.85)" : "rgba(138, 68, 36, 0.82)");
          ctx.globalAlpha = baseOpacity * (0.55 + r4 * 0.45);
          ctx.beginPath();
          ctx.ellipse(0, 0, sz, sz * 0.42, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        } else if (type === "snow") {
          const vy = 55 + r2 * 85;
          const vx = -20 + (r3 - 0.5) * 45;
          const x = ((r0 * w + t * vx + Math.sin(t * 1.3 + r1 * 8) * 24) % (w + 60) + (w + 60)) % (w + 60) - 30;
          const y = ((r1 * h + t * vy) % (h + 60) + (h + 60)) % (h + 60) - 30;
          const rad = 2 + r4 * 4.5;
          ctx.fillStyle = spec.color || "rgba(244, 246, 250, 0.9)";
          ctx.globalAlpha = baseOpacity * (0.4 + r2 * 0.6);
          ctx.beginPath();
          ctx.arc(x, y, rad, 0, Math.PI * 2);
          ctx.fill();
        } else if (type === "embers") {
          const vy = -(55 + r2 * 110);
          const vx = (r3 - 0.5) * 65;
          const x = ((r0 * w + t * vx + Math.sin(t * 2.4 + r1 * 10) * 32) % (w + 80) + (w + 80)) % (w + 80) - 40;
          const y = ((r1 * h + t * vy) % (h + 80) + (h + 80)) % (h + 80) - 40;
          const flicker = 0.45 + 0.55 * Math.abs(Math.sin(t * (4 + r4 * 5) + r0 * 9));
          const rad = 2 + r4 * 4;
          ctx.fillStyle = spec.color || (r3 > 0.45 ? "rgba(245, 138, 56, 0.95)" : "rgba(255, 206, 108, 0.95)");
          ctx.globalAlpha = baseOpacity * flicker;
          ctx.beginPath();
          ctx.arc(x, y, rad, 0, Math.PI * 2);
          ctx.fill();
        } else if (type === "rain") {
          const vx = -140 - r2 * 60;
          const vy = 980 + r3 * 420;
          const x = ((r0 * w + t * vx) % (w + 120) + (w + 120)) % (w + 120) - 60;
          const y = ((r1 * h + t * vy) % (h + 120) + (h + 120)) % (h + 120) - 60;
          const len = 22 + r4 * 32;
          ctx.strokeStyle = spec.color || "rgba(216, 228, 242, 0.52)";
          ctx.lineWidth = 1.2 + r2 * 1.1;
          ctx.globalAlpha = baseOpacity * (0.4 + r3 * 0.5);
          ctx.beginPath();
          ctx.moveTo(x, y);
          ctx.lineTo(x - len * 0.16, y + len);
          ctx.stroke();
        } else if (type === "locusts") {
          const vx = -260 - r2 * 240;
          const vy = -25 + (r3 - 0.5) * 90;
          const x = ((r0 * w + t * vx) % (w + 160) + (w + 160)) % (w + 160) - 80;
          const y = ((r1 * (h * 0.72) + t * vy + Math.sin(t * (6 + r4 * 6) + r0 * 12) * 18) % (h * 0.78) + (h * 0.78)) % (h * 0.78);
          const sz = 6 + r2 * 9;
          ctx.save();
          ctx.translate(x, y);
          ctx.rotate(-0.18 + Math.sin(t * 14 + r1 * 8) * 0.14);
          ctx.fillStyle = spec.color || "rgba(28, 22, 18, 0.85)";
          ctx.globalAlpha = baseOpacity * (0.55 + r4 * 0.4);
          ctx.beginPath();
          ctx.ellipse(0, 0, sz, sz * 0.34, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        } else {
          const vx = 14 + (r2 - 0.5) * 26;
          const vy = -10 + (r3 - 0.5) * 18;
          const x = ((r0 * w + t * vx) % w + w) % w;
          const y = ((r1 * h + t * vy) % h + h) % h;
          const rad = 1.5 + r4 * 3;
          ctx.fillStyle = spec.color || "rgba(244, 232, 206, 0.55)";
          ctx.globalAlpha = baseOpacity * (0.3 + 0.5 * Math.abs(Math.sin(t * 1.4 + r0 * 10)));
          ctx.beginPath();
          ctx.arc(x, y, rad, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      ctx.restore();
    }

    /**
     * Built-in cinema-grade declarative scene renderer for drama.json.
     * Supports camera moves/shakes, multi-actor slots with automatic ground shadows & pose swaps,
     * 6 deterministic particle presets, fullscreen/card inserts, and beat flashes — zero custom JS needed.
     */
    registerDeclarativeScene(sceneDef) {
      const SLOT_X = { left: 520, center: 960, right: 1400 };
      let rigEl = null;
      let mistCanvas = null;
      let mistEl = null;
      let particleCanvas = null;
      let bgEl = null;
      let midEls = [];
      let actorItems = [];
      let insertWrap = null;
      let insertImg = null;
      let flashEl = null;
      let vignetteEl = null;

      // Normalize single-actor legacy schema (sceneDef.actor / sceneDef.poses) into actors[]
      const actorSpecs = Array.isArray(sceneDef.actors) && sceneDef.actors.length
        ? sceneDef.actors
        : (sceneDef.actor || (sceneDef.poses && sceneDef.poses.length))
          ? [{
              id: "main-actor",
              x: sceneDef.actorX ?? 960,
              bottom: sceneDef.actorBottom ?? 168,
              maxHeight: sceneDef.actorMaxHeight ?? 640,
              src: sceneDef.actor || "",
              poses: sceneDef.poses || [],
              walkRate: sceneDef.walkRate || 0,
              motion: sceneDef.walkRate ? "walk" : "breathe",
              groundShadow: sceneDef.groundShadow !== false,
            }]
          : [];

      return this.registerScene(sceneDef, {
        init: (host, ctx) => {
          host.innerHTML = "";
          host.style.background = sceneDef.bgColor || "var(--stage-bg)";

          rigEl = document.createElement("div");
          rigEl.className = "camera-rig";
          rigEl.style.cssText = "position:absolute;inset:0;transform-origin:center center;";
          host.appendChild(rigEl);

          if (sceneDef.background) {
            bgEl = document.createElement("img");
            bgEl.className = "layer-bg";
            bgEl.src = sceneDef.background;
            rigEl.appendChild(bgEl);
          }

          midEls = (sceneDef.layers || []).map((layer) => {
            const img = document.createElement("img");
            img.className = "layer-mid";
            img.src = layer.src;
            img.style.zIndex = String(layer.z ?? 5);
            rigEl.appendChild(img);
            return { el: img, cfg: layer };
          });

          actorItems = actorSpecs.map((spec, idx) => {
            const box = document.createElement("div");
            box.className = "actor-anchor";
            const px = spec.x ?? (SLOT_X[spec.slot] ?? 960);
            const bottom = spec.bottom ?? 168;
            box.style.left = `${px}px`;
            box.style.bottom = `${bottom}px`;
            box.style.zIndex = String(spec.z ?? (20 + idx));

            // Automatic soft ground shadow so cutouts never float like stickers
            let shadowEl = null;
            if (spec.groundShadow !== false) {
              shadowEl = document.createElement("div");
              shadowEl.className = "actor-ground-shadow";
              const sw = spec.shadowWidth ?? 270;
              shadowEl.style.cssText =
                `position:absolute;left:50%;bottom:-12px;width:${sw}px;height:38px;` +
                "transform:translateX(-50%);pointer-events:none;z-index:1;" +
                "background:radial-gradient(ellipse at center, rgba(8,8,10,0.72) 0%, rgba(8,8,10,0) 72%);";
              box.appendChild(shadowEl);
            }

            const img = document.createElement("img");
            img.className = "actor-img";
            img.style.position = "relative";
            img.style.zIndex = "2";
            img.style.maxHeight = `${spec.maxHeight ?? 620}px`;
            const initialSrc = spec.src || (spec.poses && spec.poses[0] && spec.poses[0].src) || "";
            if (initialSrc) img.src = initialSrc;
            box.appendChild(img);
            rigEl.appendChild(box);
            return { box, img, shadowEl, spec, idx };
          });

          if (sceneDef.mist) {
            mistEl = document.createElement("div");
            mistEl.className = "layer-mist";
            mistEl.style.zIndex = "32";
            mistCanvas = document.createElement("canvas");
            paintMistCanvas(mistCanvas, sceneDef.mistSeed || 101, {
              color: sceneDef.mistColor || "220, 214, 198",
              alpha: sceneDef.mistAlpha ?? 0.14,
            });
            mistEl.appendChild(mistCanvas);
            rigEl.appendChild(mistEl);
          }

          if (sceneDef.particles) {
            particleCanvas = document.createElement("canvas");
            particleCanvas.width = 1920;
            particleCanvas.height = 1080;
            particleCanvas.style.cssText = "position:absolute;inset:0;width:1920px;height:1080px;pointer-events:none;z-index:35;";
            rigEl.appendChild(particleCanvas);
          }

          if (sceneDef.inserts && sceneDef.inserts.length) {
            insertWrap = document.createElement("div");
            insertWrap.className = "insert-overlay";
            insertWrap.style.zIndex = "42";
            insertImg = document.createElement("img");
            insertImg.className = "insert-img";
            insertWrap.appendChild(insertImg);
            rigEl.appendChild(insertWrap);
          }

          if (sceneDef.flashes && sceneDef.flashes.length) {
            flashEl = document.createElement("div");
            flashEl.style.cssText = "position:absolute;inset:0;pointer-events:none;z-index:48;opacity:0;";
            host.appendChild(flashEl);
          }

          vignetteEl = document.createElement("div");
          vignetteEl.className = "layer-vignette";
          vignetteEl.style.zIndex = "45";
          host.appendChild(vignetteEl);
        },
        render: (t, localT, host) => {
          const dur = Math.max(0.1, sceneDef.end - sceneDef.start);
          const u = clamp(localT / dur, 0, 1);

          // Camera rig shakes (apply cleanly to entire scene rig)
          const cam = sceneDef.camera || {};
          let shakeX = 0;
          let shakeY = 0;
          const shakes = cam.shakes || sceneDef.shakes || [];
          for (let i = 0; i < shakes.length; i++) {
            const sh = shakes[i];
            const shDur = sh.duration ?? 0.5;
            if (t >= sh.at && t <= sh.at + shDur) {
              const decay = 4.5 / Math.max(0.15, shDur);
              const off = shake(t, sh.at, sh.amp ?? 14, decay, 900 + i * 17);
              shakeX += off.x;
              shakeY += off.y;
            }
          }
          if (rigEl) {
            rigEl.style.transform = (shakeX || shakeY)
              ? `translate3d(${shakeX.toFixed(2)}px, ${shakeY.toFixed(2)}px, 0)`
              : "none";
          }

          // Background camera presets
          if (bgEl) {
            const mode = cam.mode || "push-in";
            let z0 = cam.fromScale ?? sceneDef.zoomStart;
            let z1 = cam.toScale ?? sceneDef.zoomEnd;
            let px0 = cam.panStartX ?? sceneDef.panStartX;
            let px1 = cam.panEndX ?? sceneDef.panEndX;
            let py0 = cam.panStartY ?? 0;
            let py1 = cam.panEndY ?? 0;

            if (mode === "pull-out") {
              z0 = z0 ?? 1.1; z1 = z1 ?? 1.02; px0 = px0 ?? 0; px1 = px1 ?? 0;
            } else if (mode === "pan-left") {
              z0 = z0 ?? 1.08; z1 = z1 ?? 1.08; px0 = px0 ?? 36; px1 = px1 ?? -36;
            } else if (mode === "pan-right") {
              z0 = z0 ?? 1.08; z1 = z1 ?? 1.08; px0 = px0 ?? -36; px1 = px1 ?? 36;
            } else if (mode === "static") {
              z0 = z0 ?? 1.02; z1 = z1 ?? 1.02; px0 = px0 ?? 0; px1 = px1 ?? 0;
            } else {
              // push-in / ken-burns default
              z0 = z0 ?? 1.01; z1 = z1 ?? 1.08; px0 = px0 ?? 0; px1 = px1 ?? -24;
            }
            const zoom = lerp(z0, z1, u);
            const panX = lerp(px0, px1, u);
            const panY = lerp(py0, py1, u);
            bgEl.style.transform = `translate3d(${panX.toFixed(2)}px, ${panY.toFixed(2)}px, 0) scale(${zoom.toFixed(4)})`;
          }

          for (const item of midEls) {
            const speed = item.cfg.speed ?? -24;
            const x = (item.cfg.x ?? 0) + localT * speed;
            const y = item.cfg.y ?? 0;
            const sc = item.cfg.scale ?? 1;
            item.el.style.transform = `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0) scale(${sc})`;
          }

          // Multi-actor positioning, entry/exit fade, pose swaps, breathing/walk cycle
          for (const item of actorItems) {
            const { box, img, spec, idx } = item;
            const aStart = spec.start ?? sceneDef.start;
            const aEnd = spec.end ?? sceneDef.end;
            const fadeDur = spec.fadeDur ?? 0.28;
            if (t < aStart - 0.01 || t > aEnd + 0.01) {
              box.style.opacity = "0";
              continue;
            }
            const fIn = aStart > sceneDef.start ? smoothstep(aStart, aStart + fadeDur, t) : 1;
            const fOut = aEnd < sceneDef.end ? (1 - smoothstep(aEnd - fadeDur, aEnd, t)) : 1;
            box.style.opacity = String(clamp(Math.min(fIn, fOut), 0, 1));

            let activeSrc = spec.src || (spec.poses && spec.poses[0] && spec.poses[0].src) || "";
            let poseScale = spec.scale ?? 1.0;
            let swapTransform = { scaleX: 1, scaleY: 1, rot: 0 };
            if (spec.poses && spec.poses.length) {
              for (const p of spec.poses) {
                const pt = p.at ?? p.start ?? 0;
                if (t >= pt) {
                  activeSrc = p.src;
                  if (p.scale != null) poseScale = p.scale;
                  swapTransform = computePoseSwap(t, pt);
                }
              }
            }
            if (activeSrc && img.getAttribute("src") !== activeSrc) {
              img.setAttribute("src", activeSrc);
            }

            const motion = spec.motion || (spec.walkRate ? "walk" : "breathe");
            let dy = 0;
            let drot = 0;
            if (motion === "walk") {
              const walk = computeWalkCycle(localT + idx * 0.4, [[0, spec.walkRate || 1.6]], { bobAmp: 10, rockDeg: 2.0 });
              dy = walk.y;
              drot = walk.rot;
            } else if (motion === "breathe") {
              dy = Math.sin(localT * 1.7 + idx * 1.3) * 3.5;
              drot = Math.sin(localT * 0.95 + idx * 1.1) * 0.55;
            }

            const flip = spec.flipX ? -1 : 1;
            const sx = flip * poseScale * swapTransform.scaleX;
            const sy = poseScale * swapTransform.scaleY;
            const rot = drot + swapTransform.rot;
            box.style.transform = `translate3d(-50%, ${dy.toFixed(2)}px, 0) scale(${sx.toFixed(4)}, ${sy.toFixed(4)}) rotate(${rot.toFixed(2)}deg)`;
          }

          if (mistEl) {
            const mx = -((localT * 28) % 1200);
            const mistOpacity = sceneDef.mistOpacity ?? 0.65;
            mistEl.style.opacity = String(mistOpacity);
            mistEl.style.transform = `translate3d(${mx.toFixed(2)}px, 0, 0)`;
          }

          if (particleCanvas && sceneDef.particles) {
            this._renderParticles(particleCanvas, t, sceneDef.particles);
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
              const fadeIn = smoothstep(activeInsert.start, activeInsert.start + 0.24, t);
              const fadeOut = 1 - smoothstep(activeInsert.end - 0.24, activeInsert.end, t);
              insertWrap.style.opacity = String(Math.min(fadeIn, fadeOut));
              if (insertImg.getAttribute("src") !== activeInsert.src) {
                insertImg.setAttribute("src", activeInsert.src);
              }
              const iz = lerp(activeInsert.zoomStart ?? 1.02, activeInsert.zoomEnd ?? 1.09, iu);
              if (activeInsert.mode === "card") {
                // A card is a picture-in-picture, not a takeover: it must leave the actors
                // readable, so it defaults to roughly a third of the frame instead of half.
                const cardW = activeInsert.cardWidth ?? 720;
                const cardH = activeInsert.cardHeight ?? 460;
                const scrim = activeInsert.cardScrim ?? 0.22;
                insertWrap.style.background = `rgba(10, 9, 8, ${scrim})`;
                insertWrap.style.display = "flex";
                insertWrap.style.alignItems = "center";
                insertWrap.style.justifyContent = activeInsert.position === "left" ? "flex-start"
                  : activeInsert.position === "right" ? "flex-end" : "center";
                insertWrap.style.padding = activeInsert.padding ?? "0 96px 132px 96px";
                insertImg.style.width = "auto";
                insertImg.style.height = "auto";
                insertImg.style.maxWidth = `${cardW}px`;
                insertImg.style.maxHeight = `${cardH}px`;
                insertImg.style.borderRadius = "10px";
                insertImg.style.border = "2px solid rgba(226, 200, 152, 0.45)";
                insertImg.style.boxShadow = "0 24px 64px rgba(0, 0, 0, 0.72)";
                insertImg.style.transform = `scale(${iz.toFixed(4)})`;
              } else {
                insertWrap.style.background = "transparent";
                insertWrap.style.padding = "0";
                insertImg.style.width = "100%";
                insertImg.style.height = "100%";
                insertImg.style.maxWidth = "none";
                insertImg.style.maxHeight = "none";
                insertImg.style.borderRadius = "0";
                insertImg.style.border = "none";
                insertImg.style.boxShadow = "none";
                insertImg.style.transform = `scale(${iz.toFixed(4)})`;
              }
            } else {
              insertWrap.style.opacity = "0";
            }
          }

          if (flashEl && sceneDef.flashes) {
            let maxAlpha = 0;
            let color = "#ffffff";
            for (const fl of sceneDef.flashes) {
              const fd = fl.duration ?? 0.28;
              const dt = t - fl.at;
              if (dt >= 0 && dt <= fd) {
                const a = (1 - dt / fd) * (fl.peakOpacity ?? 0.65);
                if (a > maxAlpha) {
                  maxAlpha = a;
                  color = fl.color || "#ffffff";
                }
              }
            }
            flashEl.style.background = color;
            flashEl.style.opacity = maxAlpha.toFixed(3);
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
            const showMeta = this.showPromptOverlay && this.showRoleChip && currentLine.role;
            this.elRoleChip.style.display = showMeta ? "inline-flex" : "none";
            this.elRoleChip.textContent = currentLine.role || "";
          }
          if (this.elDirection) {
            const showDir = this.showPromptOverlay && this.showDirection && currentLine.direction;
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
        if (!this.showPromptOverlay || !this.showCues || !activeCue) {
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
        if (!this.showPromptOverlay || !this.showCards || !activeCard) {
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
