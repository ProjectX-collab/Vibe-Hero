"""Vibe Hero — bridge server.

Runs the guitar listener and a local HTTP server. Claude Code's
PermissionRequest hook POSTs the pending tool request to /decision and
BLOCKS until you strum. The request context is shown in this terminal
so you always see WHAT you're approving before you strum — a strum
should never be blind.

Gesture → decision (deliberately minimal):

    strum with GREEN held    -> allow
    strum with RED held      -> deny
    everything else          -> no decision, request stays pending

A bare strum means nothing on purpose: approving is the consequential
direction, so it should cost a deliberate fret press rather than the
single easiest motion on the instrument.

Run:
    python -m vibe_hero.server
"""

import argparse
import json
import os
import queue
import threading
import time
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

# Optional consumer for input that arrives while nothing is pending, set
# by jam mode (--jam). Approvals always win: this is only ever reached
# after the waiter check below finds nothing to answer.
_idle_handler = None

# Jam mode paints the neck from the main thread while HTTP handlers print
# approval prompts from theirs. Everything that writes to the terminal
# takes this lock, so a prompt can never land inside a half-drawn frame.
_screen_lock = threading.RLock()
_renderer = None


def _announce(*lines):
    """Print above the game: clear the neck first, then print, atomically.

    With no game running (`_renderer is None`) this is a plain print, so
    the ordinary bridge behaves exactly as it always did.
    """
    with _screen_lock:
        if _renderer is not None:
            _renderer.suspend()
        for line in lines:
            print(line)


def pending() -> bool:
    """True when a permission request is waiting on a gesture."""
    with _waiters_lock:
        return bool(_waiters)


def _decide(evt: dict):
    """Map a guitar event to a permission decision, or None for "no opinion".

    Red takes precedence over every other fret: a chord containing red is
    always a deny, so a fumbled press can never turn a reject into an
    approve. Unmapped chords return None and leave the request pending.

    Allowing requires GREEN specifically. A strum with no frets held is
    the easiest thing to do by accident on a guitar, so it must not be
    the gesture that approves a command.
    """
    if evt["type"] != "strum":
        return None
    frets = set(evt["frets"])
    if "red" in frets:
        return {"behavior": "deny",
                "message": "Rejected via Vibe Hero (red fret)."}
    if frets == {"green"}:
        return {"behavior": "allow"}
    return None  # bare strum or unmapped chord — no decision


def _on_guitar_event(evt: dict):
    with _waiters_lock:
        waiter = _waiters[0] if _waiters else None
    if waiter is None:
        # Nobody waiting. Hand the input to jam mode if it's running,
        # otherwise drop it — a stray strum must never be banked as an
        # answer to the NEXT request.
        if _idle_handler is not None:
            try:
                _idle_handler(evt)
            except Exception:
                pass  # a game bug must never disturb the bridge
        return
    decision = _decide(evt)
    if decision:
        _announce(f"  🎸 {evt['type']} {evt.get('frets', [])} "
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

        _announce(f"\n⏳ APPROVAL WANTED — {_summarize(ctx)}",
                  "   green + strum = allow | red + strum = deny")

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
            _announce("   ⌛ timed out — falling back to keyboard prompt")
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


def _jam_loop(get_held):
    """Play the mini-game while no approval is pending.

    Runs in the main thread; the HTTP server runs in a background thread.
    Any failure here is swallowed and jam mode simply stops, because the
    bridge answering permission prompts matters and the game does not.
    """
    import time as _time

    from .play import Game, Renderer, summary

    global _idle_handler, _renderer
    strums = []
    _idle_handler = lambda evt: (                       # noqa: E731
        strums.append((tuple(evt["frets"]), _time.monotonic()))
        if evt["type"] == "strum" else None)

    game = Game(duration=float("inf"))
    game.start(_time.monotonic())
    try:
        with Renderer() as renderer:
            _renderer = renderer
            while True:
                now = _time.monotonic()
                if pending():
                    # The prompt cleared the neck on its way in; leave
                    # the terminal to it and drop strums meant for it.
                    strums.clear()
                    _time.sleep(0.05)
                    continue
                while strums:
                    frets, at = strums.pop(0)
                    game.on_strum(frets, at)
                game.update(now)
                with _screen_lock:
                    # Re-check under the lock: a request that arrived
                    # since the check above has already printed its
                    # prompt, and painting now would bury it.
                    if not pending():
                        renderer.frame(game, now, get_held())
                _time.sleep(1 / 30)
    except KeyboardInterrupt:
        pass
    except Exception as e:                              # pragma: no cover
        print(f"\n[jam mode stopped: {e}] — the bridge is still running.")
    finally:
        _idle_handler = None
        _renderer = None
    print(summary(game))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="vibe-hero", description="Vibe Hero approval bridge.")
    parser.add_argument(
        "--jam", action="store_true",
        help="play the mini-game while waiting for approvals")
    args = parser.parse_args(argv)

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
    print("   green + strum = allow | red + strum = deny | Ctrl+C to quit")

    if args.jam:
        # HTTP moves to a background thread so the game can own the
        # terminal. Approvals still interrupt the game immediately.
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print("   🎸 jam mode — playing until Claude Code asks for something")
        time.sleep(1.2)
        _jam_loop(lambda: set(guitar.state.frets))
        return

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nVibe Hero out. 🤘")


if __name__ == "__main__":
    main()
