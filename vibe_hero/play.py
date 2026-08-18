"""Vibe Hero — a very small Guitar Hero in your terminal.

    python -m vibe_hero.play            # play
    python -m vibe_hero.play --verify   # check your mappings.json instead

`--verify` is the real reason this exists. Confirming a mapping by reading
raw event indices is miserable; playing a game that only works when every
fret is mapped correctly is not. If you can score, your mapping is right.

Rendering is plain ANSI rather than curses, because curses isn't in the
standard library on Windows.

Note: only one process can hold the controller. Stop the bridge before
playing standalone — or run the bridge with `--jam` to play *inside* it
while waiting for approvals.
"""

import argparse
import random
import sys
import time
from dataclasses import dataclass, field
from typing import List, Optional

FRETS = ("green", "red", "yellow", "blue", "orange")

# Seconds a note takes to fall from the top of the neck to the strum line.
TRAVEL_SECONDS = 1.8

# Judgement windows, in seconds of error against the strum line.
WINDOWS = (
    (0.05, "PERFECT", 100),
    (0.11, "GREAT", 60),
    (0.20, "OK", 30),
)
MISS_AFTER = 0.20  # past this, the note is gone

ANSI = {
    "green": "\033[92m", "red": "\033[91m", "yellow": "\033[93m",
    "blue": "\033[94m", "orange": "\033[38;5;208m",
}
DIM, BOLD, RESET = "\033[2m", "\033[1m", "\033[0m"


@dataclass
class Note:
    """A single note travelling down one lane."""
    fret: str
    due: float           # monotonic time it should be strummed
    resolved: bool = False

    def progress(self, now: float) -> float:
        """0.0 at the top of the neck, 1.0 at the strum line."""
        return 1.0 - (self.due - now) / TRAVEL_SECONDS


@dataclass
class Judgement:
    rating: str
    points: int
    note: Optional[Note] = None


@dataclass
class Game:
    """Pure game state. Takes `now` explicitly so it's testable."""

    duration: float = 60.0
    seed: Optional[int] = None
    lanes: tuple = FRETS

    score: int = 0
    streak: int = 0
    best_streak: int = 0
    hits: int = 0
    misses: int = 0
    notes: List[Note] = field(default_factory=list)
    last_judgement: Optional[Judgement] = None
    started: float = 0.0
    _next_spawn: float = 0.0
    _rng: random.Random = field(default=None, repr=False)

    def __post_init__(self):
        self._rng = random.Random(self.seed)

    # ---- lifecycle -------------------------------------------------

    def start(self, now: float):
        self.started = now
        self._next_spawn = now

    def finished(self, now: float) -> bool:
        return now - self.started >= self.duration

    @property
    def multiplier(self) -> int:
        """Streak multiplier, capped — the usual rhythm-game escalation."""
        return min(1 + self.streak // 8, 4)

    @property
    def accuracy(self) -> float:
        total = self.hits + self.misses
        return 100.0 * self.hits / total if total else 0.0

    # ---- simulation ------------------------------------------------

    def update(self, now: float):
        """Spawn due notes and retire ones that fell past the window."""
        while self._next_spawn <= now and not self.finished(now):
            # Difficulty ramps: notes get closer together over time.
            elapsed = now - self.started
            gap = max(0.30, 0.70 - elapsed * 0.006)
            self.notes.append(Note(
                fret=self._rng.choice(self.lanes),
                due=self._next_spawn + TRAVEL_SECONDS,
            ))
            self._next_spawn += gap * self._rng.uniform(0.85, 1.15)

        for note in self.notes:
            if not note.resolved and now - note.due > MISS_AFTER:
                note.resolved = True
                self.misses += 1
                self.streak = 0
                self.last_judgement = Judgement("MISS", 0, note)

        self.notes = [n for n in self.notes
                      if not (n.resolved and now - n.due > 0.4)]

    def on_strum(self, frets, now: float) -> Judgement:
        """Judge a strum against the nearest unresolved note.

        Mirrors the bridge's rule that a strum is the only thing that
        commits: holding frets alone never scores.
        """
        held = set(frets)
        candidates = [n for n in self.notes
                      if not n.resolved and abs(n.due - now) <= MISS_AFTER]
        candidates.sort(key=lambda n: abs(n.due - now))

        target = next((n for n in candidates if {n.fret} == held), None)
        if target is None:
            # Strummed with the wrong fret, or with nothing near the line.
            self.streak = 0
            self.misses += 1
            for n in candidates:      # consume the note you fumbled
                n.resolved = True
                break
            self.last_judgement = Judgement("WRONG", 0)
            return self.last_judgement

        error = abs(target.due - now)
        for window, rating, points in WINDOWS:
            if error <= window:
                break
        else:                          # pragma: no cover - guarded by filter
            rating, points = "OK", 30

        target.resolved = True
        self.hits += 1
        self.streak += 1
        self.best_streak = max(self.best_streak, self.streak)
        earned = points * self.multiplier
        self.score += earned
        self.last_judgement = Judgement(rating, earned, target)
        return self.last_judgement


# ---- rendering -----------------------------------------------------

NECK_ROWS = 14


class Renderer:
    """Draws the neck with ANSI escapes. No curses, so Windows works.

    Repaints in place with *relative* cursor moves and never erases the
    whole screen. A full-screen erase costs nothing on screen but leaves
    a screenful of blank lines behind in the terminal's scrollback, so a
    copy-pasted session — a demo, a bug report — comes out padded with
    dozens of empty lines between the game and everything else.
    """

    def __init__(self, out=sys.stdout):
        self.out = out
        self._painted = False
        self._rows = 0

    def __enter__(self):
        self.out.write("\033[?25l")     # hide cursor
        self.out.flush()
        return self

    def __exit__(self, *exc):
        self.out.write("\033[?25h\033[0m\n")
        self.out.flush()

    def frame(self, game: Game, now: float, held=()):
        lines = []
        # Jam mode runs with no duration, so count up instead of down.
        if game.duration == float("inf"):
            clock = f"{now - game.started:5.0f}s"
        else:
            clock = f"{max(0.0, game.duration - (now - game.started)):4.1f}s"
        lines.append(
            f" {BOLD}♪ VIBE HERO{RESET}   score {BOLD}{game.score}{RESET}"
            f"   streak ×{game.multiplier} ({game.streak})"
            f"   {clock}"
        )
        lines.append("")

        # Each lane is a column; a note occupies the row matching its fall.
        grid = [[" " for _ in game.lanes] for _ in range(NECK_ROWS)]
        for note in game.notes:
            if note.resolved:
                continue
            row = int(note.progress(now) * (NECK_ROWS - 1))
            if 0 <= row < NECK_ROWS:
                grid[row][game.lanes.index(note.fret)] = note.fret

        for row in grid:
            cells = []
            for cell in row:
                if cell == " ":
                    cells.append(f"{DIM}   │   {RESET}")
                else:
                    cells.append(f"{ANSI[cell]}  ●●●  {RESET}")
            lines.append("  " + "".join(cells))

        # Strum line, lit for whichever frets are currently held.
        targets = []
        for fret in game.lanes:
            colour = ANSI[fret]
            mark = f"{colour}{BOLD}[●●●]{RESET}" if fret in held \
                else f"{colour}( ● ){RESET}"
            targets.append(f" {mark} ")
        lines.append("  " + "─" * (7 * len(game.lanes)))
        lines.append("  " + "".join(targets))

        j = game.last_judgement
        verdict = ""
        if j:
            colour = {"PERFECT": "\033[95m", "GREAT": "\033[92m",
                      "OK": "\033[93m"}.get(j.rating, "\033[91m")
            verdict = f"{colour}{BOLD}{j.rating}{RESET}"
            if j.points:
                verdict += f" +{j.points}"
        lines.append("")
        lines.append(f"        {verdict}")
        lines.append(f"  {DIM}strum the lit fret · Ctrl+C to quit{RESET}")

        # Step back over the previous frame rather than homing the
        # cursor, so the neck redraws wherever it happens to sit and
        # whatever was printed above it stays put.
        rewind = ""
        if self._painted:
            rewind = (f"\033[{self._rows - 1}A" if self._rows > 1 else "") + "\r"
        self.out.write(rewind
                       + "\n".join(f"\033[K{line}" for line in lines))
        self.out.flush()
        self._painted = True
        self._rows = len(lines)

    def suspend(self):
        """Erase the neck and put the cursor back where the frame began.

        Called when something that matters more than the game — an
        approval prompt — needs the terminal. Erasing forward from the
        frame's first row means the next line printed lands tight
        against the output above it, with no gap left in the scrollback.
        """
        if not self._painted:
            return
        up = f"\033[{self._rows - 1}A" if self._rows > 1 else ""
        self.out.write(up + "\r\033[J")
        self.out.flush()
        self._painted = False
        self._rows = 0


def summary(game: Game) -> str:
    return (
        f"\n  {BOLD}Final score {game.score}{RESET}\n"
        f"  {game.hits} hit / {game.misses} missed"
        f"  ·  {game.accuracy:.0f}% accuracy"
        f"  ·  best streak {game.best_streak}\n"
    )


# ---- runners -------------------------------------------------------

def play(duration: float = 60.0, seed=None) -> int:
    """Standalone game. Owns the controller for its lifetime."""
    from .guitar import Guitar

    game = Game(duration=duration, seed=seed)
    held: set = set()
    pending: List[tuple] = []

    def on_event(evt):
        if evt["type"] == "strum":
            pending.append((tuple(evt["frets"]), time.monotonic()))

    guitar = Guitar(on_event=on_event)
    try:
        name = guitar.connect()
    except RuntimeError as e:
        print(f"🎸 {e}", file=sys.stderr)
        return 1

    import threading
    threading.Thread(target=guitar.run, daemon=True).start()

    print(f"🎸 {name} — starting in 2s")
    time.sleep(2)

    now = time.monotonic()
    game.start(now)
    try:
        with Renderer() as renderer:
            while not game.finished(now) or any(
                    not n.resolved for n in game.notes):
                now = time.monotonic()
                while pending:
                    frets, at = pending.pop(0)
                    game.on_strum(frets, at)
                game.update(now)
                held = set(guitar.state.frets)
                renderer.frame(game, now, held)
                time.sleep(1 / 30)
    except KeyboardInterrupt:
        pass
    print(summary(game))
    return 0


def verify() -> int:
    """Walk the user through every control and confirm each one registers.

    This is the friendly replacement for reading raw indices out of
    diagnose: it names what it wants, and tells you what it saw.
    """
    from .guitar import Guitar

    seen_frets: set = set()
    seen_strums: set = set()

    def on_event(evt):
        if evt["type"] == "strum":
            seen_strums.add(evt["direction"])
            seen_frets.update(evt["frets"])

    guitar = Guitar(on_event=on_event)
    try:
        name = guitar.connect()
    except RuntimeError as e:
        print(f"🎸 {e}", file=sys.stderr)
        return 1

    import threading
    threading.Thread(target=guitar.run, daemon=True).start()

    print(f"🎸 {name}\n")
    print("Checking your mapping. For each fret: hold it and strum.\n")

    ok = True
    for fret in FRETS:
        print(f"  {ANSI[fret]}●{RESET} hold {fret:7} and strum … ", end="")
        sys.stdout.flush()
        deadline = time.monotonic() + 15
        while fret not in seen_frets and time.monotonic() < deadline:
            time.sleep(0.05)
        if fret in seen_frets:
            print("✓")
        else:
            print("✗ timed out")
            ok = False

    print()
    for direction in ("up", "down"):
        status = "✓" if direction in seen_strums else "✗ never seen"
        print(f"  strum {direction:5} {status}")
    if len(seen_strums) < 2:
        print(f"\n  {DIM}Only one strum direction registered. Some units "
              f"really do report one;{RESET}")
        print(f"  {DIM}the bridge works either way, so this is a warning, "
              f"not a failure.{RESET}")

    if ok:
        print("\n  Mapping looks good. Try: python -m vibe_hero.play")
    else:
        print("\n  Some frets never arrived. Re-run "
              "`python -m vibe_hero.diagnose`")
        print("  and check those indices in mappings.json.")
    return 0 if ok else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vibe-hero-play", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verify", action="store_true",
                        help="check every fret and strum registers, then exit")
    parser.add_argument("--seconds", type=float, default=60.0,
                        help="how long a run lasts (default: 60)")
    parser.add_argument("--seed", type=int, default=None,
                        help="fixed note pattern, for practice or comparison")
    args = parser.parse_args(argv)

    if args.verify:
        return verify()
    return play(duration=args.seconds, seed=args.seed)


if __name__ == "__main__":
    sys.exit(main())
