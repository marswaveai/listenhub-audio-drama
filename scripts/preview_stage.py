#!/usr/bin/env python3
"""
Live HTML preview server for an audio-drama project.

Rendering thousands of 1080p frames through headless Chrome takes minutes on a slow
machine, but the same stage plays in real time in a normal browser. This serves the
project over HTTP and opens it, so you can watch the film, check timing against the
audio, and screen-record it right away.

The preview page is the same deterministic stage used for the final render, so what you
see here is exactly what the MP4 will contain.

Usage:
    python3 scripts/preview_stage.py --project my-drama
    python3 scripts/preview_stage.py --project my-drama --hud off --at 42
    python3 scripts/preview_stage.py --project my-drama --port 8899 --no-open
"""

from __future__ import annotations

import argparse
import functools
import http.server
import socket
import socketserver
import threading
import webbrowser
from pathlib import Path


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    """Static file handler that keeps the terminal readable."""

    def log_message(self, fmt: str, *args) -> None:  # noqa: D102
        pass

    def end_headers(self) -> None:  # noqa: D102
        # Never cache, so a re-sync of drama-data.js shows up on reload
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()


def find_free_port(preferred: int) -> int:
    for port in (preferred, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
        except OSError:
            continue
    raise RuntimeError("No free port available for the preview server.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve a live HTML preview of an audio-drama stage.")
    parser.add_argument("--project", type=Path, default=Path("."), help="Project directory (contains stage/index.html)")
    parser.add_argument("--port", type=int, default=8765, help="Preferred port (falls back to any free port)")
    parser.add_argument("--at", type=float, default=0.0, help="Start position in seconds")
    parser.add_argument("--hud", choices=["on", "off"], default="on", help="off hides the control bar for clean screen recording")
    parser.add_argument("--no-open", dest="open_browser", action="store_false", help="Do not launch a browser")
    args = parser.parse_args()

    root = args.project.expanduser().resolve()
    html = root / "stage" / "index.html"
    if not html.exists():
        raise SystemExit(f"stage/index.html not found under {root}. Run init_project.py first.")

    if not (root / "stage" / "drama-data.js").exists():
        print("[warn] stage/drama-data.js is missing — run: python3 scripts/init_project.py sync " + str(root))

    port = find_free_port(args.port)
    query = ["preview=1"]
    if args.hud == "off":
        query.append("hud=0")
    if args.at:
        query.append(f"t={args.at:g}")
    url = f"http://127.0.0.1:{port}/stage/index.html?{'&'.join(query)}"

    handler = functools.partial(QuietHandler, directory=str(root))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    print("Live preview is running (Ctrl+C to stop)", flush=True)
    print(f"  project : {root}", flush=True)
    print(f"  url     : {url}", flush=True)
    if args.hud == "off":
        print("  controls: click the picture or press Space to play/pause, ←/→ to step (Shift = 1s)", flush=True)
        print("  recording: hide browser chrome (full screen), press record, then click once", flush=True)
    else:
        print("  controls: use the bar at the bottom, or add --hud off for a clean recording surface", flush=True)

    if args.open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        thread.join()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
    finally:
        httpd.shutdown()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
