#!/usr/bin/env python3
"""
Zero-Dependency Deterministic Chrome CDP + FFmpeg Renderer for cola-audio-drama.

Capabilities:
  1. --preview            : Serve the project over localhost for interactive browser review
  2. --snapshot-at t1,t2  : Capture crisp 1920x1080 PNG review frames at exact timestamps
  3. --check-determinism  : Capture timestamps forward & reverse and assert pixel diff <= 2/255
  4. Render MP4 (default) : Stream deterministic CDP frames straight into FFmpeg stdin pipe
                            (H.264 1080p30 + AAC audio, no thousands of temp PNGs on disk),
                            then verify output with ffprobe + extract first frames.
"""

from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import http.server
import io
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image


def find_chrome() -> str:
    candidates = [
        os.environ.get("CHROME_BIN", ""),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    raise RuntimeError("Chrome/Chromium not found. Install Chrome or set CHROME_BIN.")


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class QuietHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_static_server(root_dir: Path, port: int = 0) -> tuple[http.server.ThreadingHTTPServer, int]:
    actual_port = port or find_free_port()
    handler = functools.partial(QuietHTTPHandler, directory=str(root_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", actual_port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


class MinimalWebSocket:
    """Minimal RFC 6455 client over Python stdlib sockets for local Chrome DevTools Protocol."""

    def __init__(self, ws_url: str, timeout: float = 60.0):
        parsed = urllib.parse.urlparse(ws_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(handshake.encode("ascii"))

        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed unexpectedly.")
            response += chunk

        header_text = response.split(b"\r\n\r\n", 1)[0].decode("latin1")
        if " 101 " not in header_text.splitlines()[0]:
            raise RuntimeError(f"WebSocket handshake failed: {header_text.splitlines()[0]}")

        expected_accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        if expected_accept not in header_text:
            raise RuntimeError("Invalid Sec-WebSocket-Accept header.")
        self._buffer = response.split(b"\r\n\r\n", 1)[1]

    def _read_exact(self, n: int) -> bytes:
        while len(self._buffer) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buffer)))
            if not chunk:
                raise RuntimeError("WebSocket closed while reading.")
            self._buffer += chunk
        out = self._buffer[:n]
        self._buffer = self._buffer[n:]
        return out

    def send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _send_pong(self, payload: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray([0x8A, 0x80 | len(payload)]) + mask
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def recv_text(self) -> str:
        chunks = []
        while True:
            b1, b2 = self._read_exact(2)
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else b""
            data = self._read_exact(length)
            if masked:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if opcode == 0x9:
                self._send_pong(data)
                continue
            if opcode == 0x8:
                raise RuntimeError("WebSocket closed by browser.")
            if opcode in (0x1, 0x0):
                chunks.append(data)
                if fin:
                    return b"".join(chunks).decode("utf-8")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class HeadlessStageSession:
    """Manages local HTTP server + headless Chrome + CDP connection for 1920x1080 capture."""

    def __init__(self, project_root: Path, stage_rel_url: str, width: int = 1920, height: int = 1080, query: str = "export=1"):
        self.project_root = project_root.resolve()
        self.stage_rel_url = stage_rel_url.lstrip("/")
        self.width = width
        self.height = height
        self.query = query
        self.server = None
        self.chrome_proc = None
        self.ws: Optional[MinimalWebSocket] = None
        self.profile_dir = Path(tempfile.mkdtemp(prefix="cola_chrome_"))
        self._id = 0

    def __enter__(self) -> "HeadlessStageSession":
        self.server, http_port = start_static_server(self.project_root)
        cdp_port = find_free_port()
        chrome_bin = find_chrome()
        url = f"http://127.0.0.1:{http_port}/{self.stage_rel_url}?{self.query}"

        cmd = [
            chrome_bin,
            "--headless=new",
            "--disable-gpu-sandbox",
            "--no-sandbox",
            "--hide-scrollbars",
            "--mute-audio",
            "--autoplay-policy=no-user-gesture-required",
            f"--window-size={self.width},{self.height}",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={self.profile_dir}",
            url,
        ]
        self.chrome_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        ws_url = None
        deadline = time.time() + 20.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=1.0) as resp:
                    tabs = json.loads(resp.read().decode("utf-8"))
                for tab in tabs:
                    if tab.get("type") == "page" and tab.get("webSocketDebuggerUrl"):
                        ws_url = tab["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                time.sleep(0.15)
        if not ws_url:
            raise RuntimeError("Failed to connect to headless Chrome CDP endpoint.")

        self.ws = MinimalWebSocket(ws_url)
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.call(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": self.width,
                "height": self.height,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

        # Wait until window.__STAGE__ is mounted and fonts/images are settled
        deadline = time.time() + 20.0
        while time.time() < deadline:
            ready = self.eval_js(
                "Boolean(window.__STAGE__ && document.readyState === 'complete')"
            )
            if ready:
                break
            time.sleep(0.1)
        self.eval_js("document.fonts ? document.fonts.ready.then(() => true) : true", await_promise=True)
        # Wait for all images to decode
        self.eval_js(
            "Promise.all(Array.from(document.images).map(i => i.complete ? Promise.resolve() : new Promise(r => { i.onload = i.onerror = r; })))",
            await_promise=True,
        )
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.ws:
            self.ws.close()
        if self.chrome_proc:
            self.chrome_proc.terminate()
            try:
                self.chrome_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.chrome_proc.kill()
        if self.server:
            self.server.shutdown()
        shutil.rmtree(self.profile_dir, ignore_errors=True)

    def call(self, method: str, params: Optional[dict] = None) -> dict:
        assert self.ws is not None
        self._id += 1
        req_id = self._id
        self.ws.send_text(json.dumps({"id": req_id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv_text())
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP error in {method}: {msg['error']}")
                return msg.get("result", {})

    def eval_js(self, expr: str, await_promise: bool = False):
        res = self.call(
            "Runtime.evaluate",
            {"expression": expr, "returnByValue": True, "awaitPromise": await_promise},
        )
        return res.get("result", {}).get("value")

    def capture_frame_png(self, seconds: float) -> bytes:
        self.eval_js(
            f"new Promise(r => {{ window.__STAGE__.renderAt({seconds:.6f}); requestAnimationFrame(() => requestAnimationFrame(() => r(true))); }})",
            await_promise=True,
        )
        shot = self.call(
            "Page.captureScreenshot",
            {
                "format": "png",
                # Lossless, but encoded at the fastest compression level: a 1080p PNG drops
                # from ~2.9 MB to a fraction of that in encode time, which is the whole
                # bottleneck of a long render. Pixels are identical either way.
                "optimizeForSpeed": True,
                "clip": {"x": 0, "y": 0, "width": self.width, "height": self.height, "scale": 1},
            },
        )
        return base64.b64decode(shot["data"])


def probe_media(path: Path) -> dict:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    info = json.loads(out)
    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    return {
        "duration": float(info.get("format", {}).get("duration", 0.0)),
        "size_bytes": int(info.get("format", {}).get("size", 0)),
        "video": {
            "codec": v.get("codec_name"),
            "width": v.get("width"),
            "height": v.get("height"),
            "fps": v.get("r_frame_rate"),
        }
        if v
        else None,
        "audio": {"codec": a.get("codec_name"), "sample_rate": a.get("sample_rate")} if a else None,
    }


def verify_stage_nonblank(sess: HeadlessStageSession, dur: float) -> dict:
    """Guard against silent unmounted scenes, broken images, blank black frames, and caption overflow."""
    sample_times = sorted(
        {
            round(min(dur * 0.25, max(1.0, dur * 0.2)), 2),
            round(dur * 0.5, 2),
            round(dur * 0.78, 2),
        }
    )
    sample_times = [t for t in sample_times if 0.0 <= t <= dur] or [0.0]

    checks = []
    blank_hits = []
    empty_dom_hits = []
    broken_img_srcs = []
    caption_warnings = []

    for t in sample_times:
        png = sess.capture_frame_png(t)
        dom_ok = sess.eval_js(
            "(() => { const hosts = Array.from(document.querySelectorAll('#scenes-root .scene-host')); "
            "const visible = hosts.filter(h => getComputedStyle(h).display !== 'none' && parseFloat(getComputedStyle(h).opacity || '1') > 0.05); "
            "const el = visible[0] || hosts[0]; "
            "const imgs = el ? Array.from(el.querySelectorAll('img')).filter(i => (i.getAttribute('src') || '').trim()) : []; "
            "const broken = imgs.filter(i => !i.complete || i.naturalWidth === 0).map(i => i.getAttribute('src')); "
            "const cap = document.getElementById('caption-text'); "
            "const capLines = cap && cap.textContent.trim() ? Math.round(cap.getBoundingClientRect().height / (parseFloat(getComputedStyle(cap).lineHeight) || 44)) : 0; "
            "return el ? { children: el.children.length, imgs: imgs.length, broken, capLines, hostCount: hosts.length } "
            ": { children: 0, imgs: 0, broken: [], capLines: 0, hostCount: 0 }; })()"
        )
        arr = np.array(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float32)
        # Inspect main stage visual band (top 72%, excluding bottom caption bar)
        main_band = arr[: int(arr.shape[0] * 0.72), :, :]
        mean_luma = float(main_band.mean())
        std_luma = float(main_band.std())
        broken = list((dom_ok or {}).get("broken") or [])
        cap_lines = int((dom_ok or {}).get("capLines", 0))
        item = {
            "t": t,
            "mean_luma": round(mean_luma, 2),
            "std_luma": round(std_luma, 2),
            "scene_children": int((dom_ok or {}).get("children", 0)),
            "scene_imgs": int((dom_ok or {}).get("imgs", 0)),
            "broken_imgs": broken,
            "caption_lines": cap_lines,
        }
        checks.append(item)
        if item["scene_children"] == 0:
            empty_dom_hits.append(t)
        if mean_luma < 11.0 and std_luma < 14.0:
            blank_hits.append(t)
        for b in broken:
            if b not in broken_img_srcs:
                broken_img_srcs.append(b)
        if cap_lines > 2:
            caption_warnings.append({"t": t, "lines": cap_lines})

    ok = len(empty_dom_hits) == 0 and len(blank_hits) == 0 and len(broken_img_srcs) == 0
    return {
        "ok": ok,
        "checks": checks,
        "empty_dom_at": empty_dom_hits,
        "blank_frames_at": blank_hits,
        "broken_imgs": broken_img_srcs,
        "caption_warnings": caption_warnings,
    }


def _capture_segment(
    project_root: Path,
    stage_rel: str,
    width: int,
    height: int,
    query: str,
    fps: int,
    crf: int,
    start_idx: int,
    end_idx: int,
    dur: float,
    fade_out: float,
    seg_path: Path,
    label: str,
) -> dict:
    """Capture one contiguous frame range into its own H.264 segment."""
    seg_start_t = start_idx / fps
    seg_end_t = end_idx / fps
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "image2pipe", "-vcodec", "png", "-r", str(fps), "-i", "pipe:0",
    ]
    vf = []
    if fade_out > 0 and dur > fade_out and seg_end_t > dur - fade_out:
        local_start = max(0.0, (dur - fade_out) - seg_start_t)
        local_dur = max(0.05, min(fade_out, (seg_end_t - seg_start_t) - local_start))
        vf.append(f"fade=t=out:st={local_start:.3f}:d={local_dur:.3f}")
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += [
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(crf),
        "-preset", "medium", "-r", str(fps), str(seg_path),
    ]

    with HeadlessStageSession(project_root, stage_rel, width=width, height=height, query=query) as sess:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None
        t0 = time.time()
        done = 0
        try:
            for frame_idx in range(start_idx, end_idx):
                proc.stdin.write(sess.capture_frame_png(frame_idx / fps))
                done += 1
                if done % 120 == 0:
                    rate = done / max(1e-6, time.time() - t0)
                    print(
                        f"[{label}] {done}/{end_idx - start_idx} frames ({rate:.2f} fps)",
                        file=sys.stderr,
                    )
        finally:
            proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError(f"FFmpeg segment {seg_path.name} exited with code {proc.returncode}")

    return {"seg": str(seg_path), "frames": done, "seconds": round(time.time() - t0, 1),
            "fps": round(done / max(1e-6, time.time() - t0), 2)}


def render_mp4_parallel(
    project_root: Path,
    stage_rel: str,
    audio_path: Optional[Path],
    output_path: Path,
    dur: float,
    fps: int,
    width: int,
    height: int,
    query: str,
    fade_out: float,
    crf: int,
    workers: int,
) -> dict:
    """Split the timeline across independent Chrome+FFmpeg workers, then concat and mux.

    One headless tab captures well under 2 frames per second at 1080p, so a two-minute
    episode used to take an hour. Each worker owns a contiguous slice of frames, its own
    browser, and its own encoder; the slices are concatenated losslessly with the concat
    demuxer afterwards. The stage is a pure function of time, so slicing changes nothing
    about the result.
    """
    total_frames = max(1, int(round(dur * fps)))
    chunk = -(-total_frames // workers)  # ceil
    ranges = []
    for w in range(workers):
        s = w * chunk
        e = min(total_frames, (w + 1) * chunk)
        if s < e:
            ranges.append((w, s, e))
    if len(ranges) <= 1:
        return render_mp4(
            project_root, stage_rel, audio_path, output_path, dur, fps,
            width, height, query, fade_out, crf, check_visual_guard=False,
        )

    tmp_dir = Path(tempfile.mkdtemp(prefix="cola_segments_"))
    results: list[Optional[dict]] = [None] * len(ranges)
    errors: list[str] = []
    t0 = time.time()

    def run(i: int, w: int, s: int, e: int) -> None:
        try:
            results[i] = _capture_segment(
                project_root, stage_rel, width, height, query, fps, crf,
                s, e, dur, fade_out, tmp_dir / f"seg_{i:03d}.mp4", f"w{w}",
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"worker {w}: {exc}")

    threads = [
        threading.Thread(target=run, args=(i, w, s, e), daemon=True)
        for i, (w, s, e) in enumerate(ranges)
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    if errors:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise RuntimeError("Parallel render failed:\n" + "\n".join(errors))

    concat_list = tmp_dir / "concat.txt"
    concat_list.write_text(
        "".join(f"file '{r['seg']}'\n" for r in results if r), encoding="utf-8"
    )
    silent_video = tmp_dir / "joined.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat",
         "-safe", "0", "-i", str(concat_list), "-c", "copy", str(silent_video)],
        check=True,
    )

    mux = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(silent_video)]
    if audio_path and audio_path.exists():
        mux += ["-i", str(audio_path)]
    mux += ["-c:v", "copy"]
    if audio_path and audio_path.exists():
        a_filters = []
        if fade_out > 0 and dur > fade_out:
            a_filters.append(f"afade=t=out:st={dur - fade_out:.3f}:d={fade_out:.3f}")
        if a_filters:
            mux += ["-af", ",".join(a_filters)]
        mux += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    mux += ["-movflags", "+faststart", "-t", f"{dur:.3f}", str(output_path)]
    subprocess.run(mux, check=True)

    elapsed = round(time.time() - t0, 1)
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(
        json.dumps({"workers": len(ranges), "frames": total_frames,
                    "seconds": elapsed,
                    "fps": round(total_frames / max(1e-6, elapsed), 2)},
                   ensure_ascii=False),
        file=sys.stderr,
    )
    return {
        "output": str(output_path.resolve()),
        "frames": total_frames,
        "workers": len(ranges),
        "seconds": elapsed,
        "probe": probe_media(output_path),
    }


def default_workers() -> int:
    """One capture is slow, but four browsers plus four encoders can starve the machine."""
    cpu = os.cpu_count() or 2
    return max(1, min(6, cpu // 2))


def render_mp4(
    project_root: Path,
    stage_rel: str,
    audio_path: Optional[Path],
    output_path: Path,
    duration: Optional[float],
    fps: int,
    width: int,
    height: int,
    query: str,
    fade_out: float,
    crf: int,
    check_visual_guard: bool = True,
    workers: int = 1,
) -> dict:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with HeadlessStageSession(project_root, stage_rel, width=width, height=height, query=query) as sess:
        info = sess.eval_js("window.__STAGE__.getInfo()")
        dur = float(duration if duration is not None else info["duration"])
        if check_visual_guard and dur > 0.8:
            guard = verify_stage_nonblank(sess, dur)
            if not guard["ok"]:
                raise RuntimeError(
                    "Visual pre-render guard FAILED! "
                    f"empty_dom_at={guard['empty_dom_at']}, blank_frames_at={guard['blank_frames_at']}, "
                    f"broken_imgs={guard['broken_imgs']}. "
                    "Verify your declarative drama.json or window.CUSTOM_SCENES[sceneId] registration "
                    "and ensure all relative image paths exist. Use --skip-visual-guard to override.\n"
                    f"Details: {json.dumps(guard['checks'], ensure_ascii=False)}"
                )
            if guard.get("caption_warnings"):
                print(
                    f"[warn] Some sampled captions exceeded 2 lines: {guard['caption_warnings']}. "
                    "Consider running align_audio.py/mix_audio.py with --max-caption-chars 22.",
                    file=sys.stderr,
                )

    if workers > 1 and dur > 0.8:
        return render_mp4_parallel(
            project_root, stage_rel, audio_path, output_path, dur, fps,
            width, height, query, fade_out, crf, workers,
        )

    with HeadlessStageSession(project_root, stage_rel, width=width, height=height, query=query) as sess:
        total_frames = max(1, int(round(dur * fps)))

        ff_cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
        ]
        if audio_path and audio_path.exists():
            ff_cmd += ["-i", str(audio_path)]

        ff_cmd += [
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            str(crf),
            "-preset",
            "medium",
            "-movflags",
            "+faststart",
        ]
        if audio_path and audio_path.exists():
            a_filters = []
            if fade_out > 0 and dur > fade_out:
                a_filters.append(f"afade=t=out:st={dur - fade_out:.3f}:d={fade_out:.3f}")
            if a_filters:
                ff_cmd += ["-af", ",".join(a_filters)]
            ff_cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]

        ff_cmd += ["-t", f"{dur:.3f}", str(output_path)]
        ff_proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
        assert ff_proc.stdin is not None

        t0 = time.time()
        try:
            for frame_idx in range(total_frames):
                t = frame_idx / fps
                png_bytes = sess.capture_frame_png(t)
                ff_proc.stdin.write(png_bytes)
                if frame_idx == 0 or (frame_idx + 1) % max(1, fps * 5) == 0 or frame_idx == total_frames - 1:
                    elapsed = time.time() - t0
                    print(
                        f"Rendered {frame_idx + 1}/{total_frames} frames ({t:.2f}s / {dur:.2f}s) in {elapsed:.1f}s",
                        file=sys.stderr,
                    )
        finally:
            ff_proc.stdin.close()
            ret = ff_proc.wait()
            if ret != 0:
                raise RuntimeError(f"FFmpeg exited with code {ret}")

    probe = probe_media(output_path)
    return {"output": str(output_path.resolve()), "frames": total_frames, "probe": probe}


def run_snapshots(
    project_root: Path,
    stage_rel: str,
    times: list[float],
    out_dir: Path,
    width: int,
    height: int,
    query: str,
) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    with HeadlessStageSession(project_root, stage_rel, width=width, height=height, query=query) as sess:
        for t in times:
            png = sess.capture_frame_png(t)
            out_file = out_dir / f"snap_{t:07.2f}s.png"
            out_file.write_bytes(png)
            saved.append(str(out_file.resolve()))
    return saved


def check_determinism(
    project_root: Path,
    stage_rel: str,
    times: list[float],
    width: int,
    height: int,
    query: str,
) -> dict:
    """Capture timestamps forward and reverse and compute pixel diff (must be <= 2/255)."""
    forward_imgs: dict[float, np.ndarray] = {}
    reverse_imgs: dict[float, np.ndarray] = {}
    with HeadlessStageSession(project_root, stage_rel, width=width, height=height, query=query) as sess:
        for t in times:
            png = sess.capture_frame_png(t)
            forward_imgs[t] = np.array(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.int16)
        for t in reversed(times):
            png = sess.capture_frame_png(t)
            reverse_imgs[t] = np.array(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.int16)

    results = []
    max_all = 0
    for t in times:
        diff = np.abs(forward_imgs[t] - reverse_imgs[t])
        max_d = int(diff.max())
        mean_d = float(diff.mean())
        max_all = max(max_all, max_d)
        results.append({"t": t, "max_diff": max_d, "mean_diff": round(mean_d, 4)})
    return {"ok": max_all <= 2, "max_diff_255": max_all, "points": results}


def main() -> int:
    parser = argparse.ArgumentParser(description="Render, preview, or verify a cola-audio-drama stage.")
    parser.add_argument("--project", type=Path, default=Path("."), help="Project root directory")
    parser.add_argument("--stage", default="stage/index.html", help="Stage HTML path relative to project root")
    parser.add_argument("--audio", type=Path, default=None, help="Audio track to mux into MP4")
    parser.add_argument("--output", type=Path, default=Path("output.mp4"), help="Output MP4 path")
    parser.add_argument("--duration", type=float, default=None, help="Override stage duration (seconds)")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--fade-out", type=float, default=0.35)
    parser.add_argument("--crf", type=int, default=18)
    parser.add_argument("--sub", type=int, default=1, choices=[0, 1], help="Show captions (1/0)")
    parser.add_argument("--prompt-overlay", type=int, default=1, choices=[0, 1], help="Show role/direction/SFX cues (1/0)")
    parser.add_argument("--preview", action="store_true", help="Serve interactive browser preview")
    parser.add_argument("--port", type=int, default=0, help="Port for --preview")
    parser.add_argument("--snapshot-at", default=None, help="Comma-separated timestamps to snapshot (e.g. 0,1.5,8.0)")
    parser.add_argument("--snapshot-dir", type=Path, default=Path("review"))
    parser.add_argument("--check-determinism", default=None, help="Comma-separated timestamps for forward/reverse pixel diff")
    parser.add_argument("--skip-visual-guard", action="store_true", help="Disable pre-render blank-frame / empty-scene guard")
    parser.add_argument(
        "--workers",
        type=int,
        default=0,
        help="Parallel render workers (0 = auto: half the CPU cores, capped at 6). Each worker runs its own headless Chrome and encoder.",
    )
    parser.add_argument(
        "--skip-preview-gate",
        action="store_true",
        help="Render without a preview approval. Only for CI and throwaway tests — a film nobody watched is a film that ships broken.",
    )
    args = parser.parse_args()

    project_root = args.project.resolve()
    query = f"export=1&sub={args.sub}&prompt={args.prompt_overlay}"

    if args.preview:
        server, port = start_static_server(project_root, port=args.port)
        url = f"http://127.0.0.1:{port}/{args.stage.lstrip('/')}?sub={args.sub}&prompt={args.prompt_overlay}"
        print(f"Preview running at: {url}", flush=True)
        print("Press Ctrl+C to stop.", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            server.shutdown()
        return 0

    if args.snapshot_at:
        times = [float(x.strip()) for x in args.snapshot_at.split(",") if x.strip()]
        saved = run_snapshots(project_root, args.stage, times, args.snapshot_dir, args.width, args.height, query)
        print(json.dumps({"snapshots": saved}, ensure_ascii=False, indent=2))
        return 0

    if args.check_determinism:
        times = [float(x.strip()) for x in args.check_determinism.split(",") if x.strip()]
        res = check_determinism(project_root, args.stage, times, args.width, args.height, query)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1

    if not args.skip_preview_gate:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from preview_stage import check_signoff

        approved, reason = check_signoff(project_root)
        if not approved:
            print(
                "Render blocked: " + reason + "\n"
                "Preview first, show it to the user, get a yes, then approve. "
                "Staging mistakes survive a perfect render — see references/staging.md.",
                file=sys.stderr,
            )
            return 2
        print(f"[gate] {reason}", file=sys.stderr)

    res = render_mp4(
        project_root=project_root,
        stage_rel=args.stage,
        audio_path=args.audio,
        output_path=args.output,
        duration=args.duration,
        fps=args.fps,
        width=args.width,
        height=args.height,
        query=query,
        fade_out=args.fade_out,
        crf=args.crf,
        check_visual_guard=not args.skip_visual_guard,
        workers=args.workers or default_workers(),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
