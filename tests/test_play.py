"""Tests for the mini-game's scoring logic.

Game state is driven by an explicit `now`, so none of this needs a
terminal, a clock, or a guitar.
"""

import io
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vibe_hero.play import FRETS, Game, Note, Renderer, summary  # noqa: E402


def game_with_note(fret="green", due=10.0):
    """A game holding exactly one note, with auto-spawning suppressed.

    Pushing _next_spawn past the end keeps update() from generating its
    own notes, so a test sees only the note it placed.
    """
    game = Game(seed=1)
    game.start(0.0)
    game._next_spawn = float("inf")
    game.notes = [Note(fret=fret, due=due)]
    return game


class TestJudging:
    @pytest.mark.parametrize("error,expected", [
        (0.0, "PERFECT"), (0.04, "PERFECT"),
        (0.08, "GREAT"), (0.10, "GREAT"),
        (0.15, "OK"), (0.19, "OK"),
    ])
    def test_timing_windows(self, error, expected):
        game = game_with_note()
        assert game.on_strum(["green"], 10.0 + error).rating == expected

    def test_early_and_late_score_the_same(self):
        early = game_with_note().on_strum(["green"], 9.92)
        late = game_with_note().on_strum(["green"], 10.08)
        assert early.rating == late.rating == "GREAT"

    def test_strum_far_from_any_note_is_wrong(self):
        game = game_with_note()
        assert game.on_strum(["green"], 5.0).rating == "WRONG"
        assert game.streak == 0

    def test_wrong_fret_does_not_score(self):
        game = game_with_note(fret="green")
        assert game.on_strum(["red"], 10.0).rating == "WRONG"
        assert game.score == 0

    def test_extra_fret_held_does_not_count(self):
        """Chords aren't notes: green+red is not a green note."""
        game = game_with_note(fret="green")
        assert game.on_strum(["green", "red"], 10.0).rating == "WRONG"

    def test_holding_frets_without_strumming_never_scores(self):
        """Same rule as the bridge: only a strum commits."""
        game = game_with_note()
        game.update(10.0)
        assert game.score == 0 and game.hits == 0


class TestStreakAndScore:
    def test_streak_builds_and_multiplies(self):
        game = Game(seed=1)
        game.start(0.0)
        assert game.multiplier == 1
        for i in range(8):
            game.notes.append(Note(fret="green", due=float(i)))
            game.on_strum(["green"], float(i))
        assert game.streak == 8
        assert game.multiplier == 2

    def test_multiplier_is_capped(self):
        game = Game(seed=1)
        game.start(0.0)
        game.streak = 500
        assert game.multiplier == 4

    def test_miss_resets_streak_but_not_score(self):
        game = game_with_note()
        game.on_strum(["green"], 10.0)
        earned = game.score
        game.notes.append(Note(fret="red", due=20.0))
        game.update(20.0 + 0.5)          # let it fall past the window
        assert game.streak == 0
        assert game.score == earned      # points already banked stay banked
        assert game.misses == 1

    def test_accuracy_and_best_streak(self):
        game = game_with_note()
        game.on_strum(["green"], 10.0)
        game.on_strum(["green"], 50.0)   # nothing there -> miss
        assert game.hits == 1 and game.misses == 1
        assert game.accuracy == 50.0
        assert game.best_streak == 1

    def test_accuracy_with_no_input_does_not_divide_by_zero(self):
        assert Game(seed=1).accuracy == 0.0


class TestNoteFlow:
    def test_notes_spawn_over_time(self):
        game = Game(seed=7, duration=10)
        game.start(0.0)
        game.update(5.0)
        assert len(game.notes) > 1
        assert all(n.fret in FRETS for n in game.notes)

    def test_a_note_cannot_be_hit_twice(self):
        game = game_with_note()
        assert game.on_strum(["green"], 10.0).rating == "PERFECT"
        assert game.on_strum(["green"], 10.01).rating == "WRONG"
        assert game.hits == 1

    def test_progress_runs_top_to_line(self):
        note = Note(fret="green", due=10.0)
        assert note.progress(10.0) == pytest.approx(1.0)
        assert note.progress(10.0 - 1.8) == pytest.approx(0.0)

    def test_seed_makes_runs_reproducible(self):
        def run(seed):
            g = Game(seed=seed, duration=20)
            g.start(0.0)
            g.update(10.0)
            return [(n.fret, round(n.due, 4)) for n in g.notes]
        assert run(42) == run(42)
        assert run(42) != run(43)

    def test_game_ends_after_its_duration(self):
        game = Game(seed=1, duration=30)
        game.start(100.0)
        assert not game.finished(129.0)
        assert game.finished(130.0)

    def test_no_notes_spawn_past_the_end(self):
        game = Game(seed=1, duration=5)
        game.start(0.0)
        game.update(60.0)
        assert all(n.due <= 5.0 + 1.8 + 1 for n in game.notes)


def test_summary_renders_without_a_game_played():
    assert "Final score" in summary(Game(seed=1))


class TestRendererLeavesScrollbackAlone:
    """The neck must repaint in place without erasing the screen.

    A full-screen erase (\033[2J) looks fine live but fills the
    terminal's scrollback with blank lines, so a copied session comes
    out padded with dozens of empty rows between the game and the
    approval prompts. These are the properties that prevent that.
    """

    def render(self, frames=1):
        out = io.StringIO()
        game = Game(seed=1, duration=float("inf"))
        game.start(0.0)
        renderer = Renderer(out=out)
        for i in range(frames):
            game.update(float(i))
            renderer.frame(game, float(i))
        return renderer, out

    def test_never_erases_the_whole_screen(self):
        _, out = self.render(frames=3)
        assert "\033[2J" not in out.getvalue()

    def test_never_homes_the_cursor(self):
        # Homing would drag the neck to the top of the screen, over
        # whatever the bridge had already printed there.
        _, out = self.render(frames=3)
        assert "\033[H" not in out.getvalue()

    def test_repaint_steps_back_exactly_one_frame(self):
        renderer, out = self.render(frames=1)
        rows = renderer._rows
        first = out.getvalue()
        renderer.frame(Game(seed=1, duration=float("inf")), 1.0)
        repaint = out.getvalue()[len(first):]
        assert repaint.startswith(f"\033[{rows - 1}A\r")

    def test_suspend_erases_forward_from_the_frame_start(self):
        renderer, out = self.render(frames=1)
        rows, before = renderer._rows, len(out.getvalue())
        renderer.suspend()
        assert out.getvalue()[before:] == f"\033[{rows - 1}A\r\033[J"

    def test_suspend_is_a_no_op_before_anything_is_painted(self):
        out = io.StringIO()
        Renderer(out=out).suspend()
        assert out.getvalue() == ""

    def test_frame_after_suspend_paints_fresh_where_the_cursor_is(self):
        # No stepping back over a frame that is no longer on screen —
        # the neck simply flows on below whatever the prompt printed.
        renderer, out = self.render(frames=1)
        renderer.suspend()
        before = len(out.getvalue())
        renderer.frame(Game(seed=1, duration=float("inf")), 2.0)
        assert not re.match(r"\033\[\d*[AH]", out.getvalue()[before:])
