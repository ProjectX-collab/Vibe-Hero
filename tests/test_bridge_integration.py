"""End-to-end test of the hook ↔ bridge contract, without a guitar.

Starts the real bridge HTTP handler on an ephemeral port, runs the real
hook as a subprocess against it, and injects guitar events directly into
the server's decision path. This covers the four paths that otherwise
only get tested by hand: allow, deny, bridge timeout, and bridge down.
"""

import json
import os
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)
HOOK = os.path.join(REPO_ROOT, "hooks", "vibe_hero_hook.py")


@pytest.fixture
def bridge():
    """A real bridge on an ephemeral port, with a short wait timeout."""
    pytest.importorskip("pygame", reason="pygame not installed")
    from vibe_hero import server as srv

    original_wait = srv.WAIT_SECONDS
    srv.WAIT_SECONDS = 3  # keep the timeout test quick

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]

    yield srv, f"http://127.0.0.1:{port}/decision"

    httpd.shutdown()
    httpd.server_close()
    srv.WAIT_SECONDS = original_wait
    srv._waiters.clear()


def run_hook(url, payload=None, timeout=30):
    payload = payload or {"tool_name": "Bash", "tool_input": {"command": "ls"}}
    return subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=timeout,
        env={**os.environ, "VIBE_HERO_URL": url},
    )


def strum_when_ready(srv, frets, tries=100):
    """Wait for the hook's request to register, then play a gesture."""
    for _ in range(tries):
        if srv._waiters:
            srv._on_guitar_event(
                {"type": "strum", "direction": "down", "frets": list(frets)})
            return True
        time.sleep(0.05)
    return False


def test_strum_allows_end_to_end(bridge):
    srv, url = bridge
    threading.Thread(
        target=strum_when_ready, args=(srv, []), daemon=True).start()

    result = run_hook(url)

    assert result.returncode == 0
    decision = json.loads(result.stdout)["hookSpecificOutput"]["decision"]
    assert decision["behavior"] == "allow"


def test_red_fret_denies_end_to_end(bridge):
    srv, url = bridge
    threading.Thread(
        target=strum_when_ready, args=(srv, ["red"]), daemon=True).start()

    result = run_hook(url)

    assert result.returncode == 0
    decision = json.loads(result.stdout)["hookSpecificOutput"]["decision"]
    assert decision["behavior"] == "deny"
    assert decision.get("message")


def test_unmapped_chord_leaves_request_pending(bridge):
    """A chord with no meaning must not resolve the prompt either way."""
    srv, url = bridge
    threading.Thread(
        target=strum_when_ready, args=(srv, ["yellow"]), daemon=True).start()

    result = run_hook(url)  # falls through to the 3s bridge timeout

    assert result.returncode == 0
    assert result.stdout.strip() == ""


def test_timeout_yields_no_decision(bridge):
    """Nobody strums: the bridge 204s and the keyboard prompt applies."""
    _, url = bridge

    result = run_hook(url)

    assert result.returncode == 0
    assert result.stdout.strip() == ""


def test_bridge_down_fails_open():
    """The whole point: an unplugged guitar never blocks the session."""
    result = run_hook("http://127.0.0.1:1/decision", timeout=30)

    assert result.returncode == 0
    assert result.stdout.strip() == ""
    assert "bridge unavailable" in result.stderr


def test_stray_strum_does_not_preanswer_the_next_request(bridge):
    """Guards the v0.1 stale-decision bug: input with no waiter is dropped."""
    srv, url = bridge

    srv._on_guitar_event(
        {"type": "strum", "direction": "down", "frets": []})  # nobody waiting

    result = run_hook(url)  # must still time out, not inherit that strum

    assert result.stdout.strip() == ""
