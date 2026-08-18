"""Hardware-free tests for the gesture → decision logic and hook envelope.

No guitar, no dongle, no Claude Code — these run in CI. Everything that
needs real hardware is documented in CONTRIBUTING.md as a manual check.
"""

import importlib.util
import json
import os
import sys

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)


@pytest.fixture(scope="module")
def server():
    """vibe_hero.server, or skip.

    server imports guitar, which imports pygame at module load. Only the
    tests that actually need the decision logic are skipped when pygame is
    missing — the hook-envelope and mapping tests still run everywhere.
    """
    pytest.importorskip("pygame", reason="pygame not installed")
    import vibe_hero.server
    return vibe_hero.server


def strum(*frets, direction="down"):
    return {"type": "strum", "direction": direction, "frets": list(frets)}


class TestDecide:
    def test_bare_strum_decides_nothing(self, server):
        """The easiest accidental motion must not approve anything."""
        assert server._decide(strum()) is None

    def test_green_strum_allows(self, server):
        assert server._decide(strum("green"))["behavior"] == "allow"

    def test_red_strum_denies(self, server):
        decision = server._decide(strum("red"))
        assert decision["behavior"] == "deny"
        # Claude Code surfaces `message` to the model as the deny reason.
        assert decision.get("message")

    @pytest.mark.parametrize("chord", [
        ("red", "green"),
        ("red", "blue", "orange"),
        ("green", "red"),
    ])
    def test_red_wins_over_any_other_fret(self, server, chord):
        """A fumbled extra fret must never turn a reject into an approve."""
        assert server._decide(strum(*chord))["behavior"] == "deny"

    @pytest.mark.parametrize("chord", [
        ("yellow",), ("blue",), ("orange",), ("green", "blue"),
        ("green", "orange"),
    ])
    def test_unmapped_chords_are_ignored(self, server, chord):
        assert server._decide(strum(*chord)) is None

    def test_both_strum_directions_decide(self, server):
        up = server._decide(strum("green", direction="up"))
        down = server._decide(strum("green", direction="down"))
        assert up["behavior"] == down["behavior"] == "allow"

    @pytest.mark.parametrize("evt", [
        {"type": "star_power"},
        {"type": "start"},
    ])
    def test_non_strum_events_never_decide(self, server, evt):
        """Frets and star power alone must not answer a prompt — only a strum."""
        assert server._decide(evt) is None


class TestSummarize:
    def test_bash_command(self, server):
        assert server._summarize(
            {"tool_name": "Bash", "tool_input": {"command": "ls -la"}}
        ) == "Bash: ls -la"

    def test_file_path_and_url_fallbacks(self, server):
        assert "a.py" in server._summarize(
            {"tool_name": "Edit", "tool_input": {"file_path": "a.py"}})
        assert "example.com" in server._summarize(
            {"tool_name": "WebFetch", "tool_input": {"url": "example.com"}})

    def test_newlines_collapse_to_one_line(self, server):
        out = server._summarize(
            {"tool_name": "Bash", "tool_input": {"command": "a\nb"}})
        assert "\n" not in out

    def test_long_detail_is_truncated(self, server):
        out = server._summarize(
            {"tool_name": "Bash", "tool_input": {"command": "x" * 500}})
        assert len(out) < 150

    @pytest.mark.parametrize("ctx", [
        {}, {"tool_name": "Read"}, {"tool_name": "Read", "tool_input": None},
    ])
    def test_missing_fields_never_raise(self, server, ctx):
        assert isinstance(server._summarize(ctx), str)


class TestHookEnvelope:
    """Guards the Claude Code output schema.

    Verified against the hooks reference: a PermissionRequest decision
    lives at hookSpecificOutput.decision.behavior. If Claude Code ever
    changes this, these tests should be updated together with
    emit_decision() — they are the canary.
    """

    @staticmethod
    def load_hook():
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "hooks", "vibe_hero_hook.py",
        )
        spec = importlib.util.spec_from_file_location("vibe_hero_hook", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_envelope_shape(self, capsys):
        self.load_hook().emit_decision({"behavior": "allow"})
        payload = json.loads(capsys.readouterr().out)
        hook_output = payload["hookSpecificOutput"]
        assert hook_output["hookEventName"] == "PermissionRequest"
        assert hook_output["decision"]["behavior"] == "allow"

    def test_deny_message_survives_the_envelope(self, capsys):
        self.load_hook().emit_decision({"behavior": "deny", "message": "nope"})
        payload = json.loads(capsys.readouterr().out)
        assert payload["hookSpecificOutput"]["decision"]["message"] == "nope"

    def test_emits_exactly_one_json_line(self, capsys):
        """Claude Code parses stdout as a single JSON document."""
        self.load_hook().emit_decision({"behavior": "allow"})
        assert len(capsys.readouterr().out.strip().splitlines()) == 1

    def test_hook_needs_only_the_standard_library(self):
        """The hook must run under a bare python3, not the pygame env."""
        module = self.load_hook()
        assert not hasattr(module, "pygame")


class TestMappings:
    def test_example_mapping_is_valid_and_complete(self):
        from vibe_hero import example_mappings_path

        pytest.importorskip("pygame", reason="pygame not installed")
        from vibe_hero.guitar import DEFAULT_BUTTON_MAP

        with open(example_mappings_path()) as f:
            buttons = json.load(f)["buttons"]

        # Every control the listener knows about must be present, so a user
        # editing the example never has to guess a key name.
        assert set(DEFAULT_BUTTON_MAP) <= set(buttons)
        for name, index in buttons.items():
            assert index is None or isinstance(index, int), name

    def test_example_mapping_has_no_duplicate_indices(self):
        from vibe_hero import example_mappings_path

        with open(example_mappings_path()) as f:
            buttons = json.load(f)["buttons"]
        used = [i for i in buttons.values() if i is not None]
        assert len(used) == len(set(used)), "two controls share a button index"
