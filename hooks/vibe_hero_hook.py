#!/usr/bin/env python3
"""Vibe Hero — Claude Code PermissionRequest hook.

Claude Code invokes this script whenever it wants permission to run a
tool. We POST the full hook input (tool name + tool input) to the Vibe
Hero bridge so your terminal shows WHAT is being approved, then wait
for a guitar gesture and return the decision as JSON on stdout.

Fail-safe philosophy: on ANY failure (bridge down, timeout, bad
response) we exit 0 with NO output = "no decision", and Claude Code
falls back to its normal keyboard permission prompt. An unplugged
guitar never bricks your session.

Output schema (verified July 2026): decisions are wrapped as
{"hookSpecificOutput": {"hookEventName": "PermissionRequest",
"decision": {"behavior": "allow"|"deny", ...}}}. If a future Claude
Code version changes this, emit_decision() is the only place to edit.
Reference: https://code.claude.com/docs/en/hooks
"""

import json
import os
import sys
import urllib.request

BRIDGE_URL = os.environ.get("VIBE_HERO_URL",
                            "http://127.0.0.1:8787/decision")
TIMEOUT_SECONDS = 310  # slightly above the server's internal wait


def emit_decision(decision: dict):
    """Wrap and print the decision in the envelope Claude Code expects.

    Verified against current docs: PermissionRequest decisions live at
    hookSpecificOutput.decision.behavior (allow | deny).
    """
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": decision,
        }
    }))


def main():
    try:
        hook_input = json.load(sys.stdin)
    except Exception:
        hook_input = {}

    payload = json.dumps(hook_input).encode()
    req = urllib.request.Request(
        BRIDGE_URL, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            if resp.status != 200:      # 204 = timeout/no decision
                sys.exit(0)
            decision = json.loads(resp.read().decode())
    except Exception as e:
        print(f"[vibe-hero] bridge unavailable ({e}); "
              f"keyboard prompt applies.", file=sys.stderr)
        sys.exit(0)

    if isinstance(decision, dict) and decision.get("behavior"):
        emit_decision(decision)
    sys.exit(0)


if __name__ == "__main__":
    main()
