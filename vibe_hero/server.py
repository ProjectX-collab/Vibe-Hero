"""Vibe Hero — bridge server.

Runs the guitar listener and a local HTTP server. Claude Code's
PermissionRequest hook POSTs the pending tool request to /decision and
BLOCKS until you strum. The request context is shown in this terminal
so you always see WHAT you're approving before you strum — a strum
should never be blind.

Gesture → decision (v0, deliberately minimal):

    strum with NO frets      -> allow
    strum with GREEN held    -> allow
    strum with RED held      -> deny

Run:
    python -m vibe_hero.server
"""

import json
import os
import queue
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .guitar import Guitar

# Loopback only: this endpoint answers permission prompts, so it must not
# be reachable from the network. Change the port if 8787 is taken, and set
# VIBE_HERO_URL to match for the hook.
HOST = os.environ.get("VIBE_HERO_HOST", "127.0.0.1")
PORT = int(os.environ.get("VIBE_HERO_PORT", "8787"))

# Must stay below the hook's Claude Code `timeout` (see settings.example.json)
# so the bridge, not Claude Code, decides when to give up.
WAIT_SECONDS = 300

# Each pending permission request registers its own single-slot queue.
# Guitar decisions go to the OLDEST waiter only; strums with no waiter
# are discarded. This prevents a stray strum from pre-answering the
# next request (the v0.1 stale-decision bug).
_waiters: "deque[queue.Queue]" = deque()
_waiters_lock = threading.Lock()


def _decide(evt: dict):
    """Map a guitar event to a permission decision, or None for "no opinion".

    Red takes precedence over every other fret: a chord containing red is
    always a deny, so a fumbled press can never turn a reject into an
    approve. Unmapped chords return None and leave the request pending.
    """
    if evt["type"] != "strum":
        return None
    frets = set(evt["frets"])
    if "red" in frets:
        return {"behavior": "deny",
                "message": "Rejected via Vibe Hero (red fret)."}
    if not frets or frets == {"green"}:
        return {"behavior": "allow"}
    return None  # unmapped chord — ignored in v0


def _on_guitar_event(evt: dict):
    with _waiters_lock:
        waiter = _waiters[0] if _waiters else None
    if waiter is None:
        return  # nobody waiting; ignore stray input
    decision = _decide(evt)
    if decision:
        print(f"  🎸 {evt['type']} {evt.get('frets', [])} "
              f"-> {decision['behavior'].upper()}")
        try:
            waiter.put_nowait(decision)
        except queue.Full:
            pass  # this waiter already has its answer


def _summarize(ctx: dict) -> str:
    """One glanceable line describing what Claude Code wants to do."""
    tool = ctx.get("tool_name", "?")
    ti = ctx.get("tool_input", {}) or {}
    detail = (ti.get("command") or ti.get("file_path")
              or ti.get("url") or "")
    detail = str(detail).replace("\n", " ⏎ ")
    if len(detail) > 100:
        detail = detail[:100] + "…"
    return f"{tool}: {detail}" if detail else tool


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence default request logging
        pass

    def do_POST(self):
        if self.path != "/decision":
            self.send_response(404)
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        try:
            ctx = json.loads(self.rfile.read(length)) if length else {}
        except json.JSONDecodeError:
            ctx = {}

        my_queue: queue.Queue = queue.Queue(maxsize=1)
        with _waiters_lock:
            _waiters.append(my_queue)

        print(f"\n⏳ APPROVAL WANTED — {_summarize(ctx)}")
        print("   strum = allow | red + strum = deny")

        try:
            decision = my_queue.get(timeout=WAIT_SECONDS)
        except queue.Empty:
            decision = None  # timeout: no decision, keyboard prompt applies
        finally:
            with _waiters_lock:
                try:
                    _waiters.remove(my_queue)
                except ValueError:
                    pass

        if decision is None:
            print("   ⌛ timed out — falling back to keyboard prompt")
            self.send_response(204)
            self.end_headers()
            return

        body = json.dumps(decision).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"vibe hero ok")
        else:
            self.send_response(404)
            self.end_headers()


def main():
    guitar = Guitar(on_event=_on_guitar_event)
    try:
        print(f"🎸 Vibe Hero connected: {guitar.connect()}")
    except RuntimeError as e:
        raise SystemExit(f"🎸 {e}")

    threading.Thread(target=guitar.run, daemon=True).start()

    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError as e:
        raise SystemExit(
            f"Can't bind {HOST}:{PORT} ({e}).\n"
            f"Another Vibe Hero bridge is probably already running. Stop it, "
            f"or set VIBE_HERO_PORT here and VIBE_HERO_URL for the hook."
        )

    print(f"🔌 Bridge listening on http://{HOST}:{PORT}")
    print("   strum = allow | red + strum = deny | Ctrl+C to quit")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nVibe Hero out. 🤘")


if __name__ == "__main__":
    main()
