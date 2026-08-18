"""Vibe Hero — guitar input layer.

Reads a Guitar Hero-style USB controller (e.g. DOYO/NBCP PC/PS3 guitar)
via pygame's joystick API and translates raw button events into
semantic guitar events: frets, strum, star power, start/select.

Button indices vary between controller clones. Run `python -m
vibe_hero.diagnose` first to discover YOUR controller's mapping, then
write it into mappings.json.
"""

import json
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import mappings_path

# Must be set BEFORE pygame is imported/initialized:
# - dummy video driver: no window needed for joystick reading
# - background events: keep receiving input while another app has focus
#   (you'll be looking at the Claude Code terminal, not this process)
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

import pygame  # noqa: E402

DEFAULT_BUTTON_MAP = {
    "green": 0,
    "red": 1,
    "yellow": 2,
    "blue": 3,
    "orange": 4,
    "star_power": 8,   # often "select"/"back" on clones
    "start": 9,
    # Some clones send strum as plain buttons instead of the D-pad hat.
    # Discover with diagnose, then set these; leave null to use the hat.
    "strum_up": None,
    "strum_down": None,
}

STRUM_HAT_INDEX = 0


@dataclass
class GuitarState:
    """Snapshot of currently held inputs."""
    frets: set = field(default_factory=set)   # e.g. {"green", "red"}


class Guitar:
    """Polls the controller and emits semantic events via callback.

    Events sent to the callback (dict):
      {"type": "strum", "direction": "up"|"down", "frets": ["green", ...]}
      {"type": "star_power"}
      {"type": "start"}
    """

    def __init__(self, on_event: Callable[[dict], None],
                 button_map: Optional[dict] = None):
        self.on_event = on_event
        self.button_map = button_map or self._load_mapping()
        self.state = GuitarState()
        self._joystick = None

    @staticmethod
    def _load_mapping() -> dict:
        """Merge mappings.json over the defaults.

        The defaults are a guess that is wrong on most clones, so say so
        loudly rather than letting the user wonder why strumming does
        nothing. A missing mapping is not fatal — some units really do
        match the defaults, and finding out is the point of diagnose.
        """
        path = mappings_path()
        merged = dict(DEFAULT_BUTTON_MAP)
        if not os.path.exists(path):
            print(
                f"[vibe-hero] No mapping at {path} — falling back to generic\n"
                f"[vibe-hero] defaults, which are wrong on many clones. If the\n"
                f"[vibe-hero] frets or strum don't respond, run:\n"
                f"[vibe-hero]     python -m vibe_hero.diagnose",
                file=sys.stderr,
            )
            return merged
        with open(path) as f:
            merged.update(json.load(f).get("buttons", {}))
        return merged

    def connect(self) -> str:
        pygame.init()
        pygame.joystick.init()
        if pygame.joystick.get_count() == 0:
            raise RuntimeError(
                "No joystick detected. Check that the dongle is plugged in "
                "and the guitar is powered on and paired. If it shows up as "
                "a keyboard rather than a gamepad, run "
                "`python -m vibe_hero.diagnose --keyboard` — see the README "
                "section 'My guitar isn't detected'."
            )
        self._joystick = pygame.joystick.Joystick(0)
        self._joystick.init()
        return self._joystick.get_name()

    def _fret_name(self, button_index: int) -> Optional[str]:
        for name in ("green", "red", "yellow", "blue", "orange"):
            if self.button_map.get(name) == button_index:
                return name
        return None

    def _strum(self, direction: str):
        self.on_event({
            "type": "strum",
            "direction": direction,
            "frets": sorted(self.state.frets),
        })

    def run(self):
        """Blocking poll loop. Run in a background thread."""
        clock = pygame.time.Clock()
        while True:
            for event in pygame.event.get():
                self._handle(event)
            clock.tick(120)

    def _handle(self, event):
        if event.type == pygame.JOYBUTTONDOWN:
            fret = self._fret_name(event.button)
            if fret:
                self.state.frets.add(fret)
            elif event.button == self.button_map.get("strum_up"):
                self._strum("up")
            elif event.button == self.button_map.get("strum_down"):
                self._strum("down")
            elif event.button == self.button_map.get("star_power"):
                self.on_event({"type": "star_power"})
            elif event.button == self.button_map.get("start"):
                self.on_event({"type": "start"})

        elif event.type == pygame.JOYBUTTONUP:
            fret = self._fret_name(event.button)
            if fret:
                self.state.frets.discard(fret)

        elif event.type == pygame.JOYHATMOTION and event.hat == STRUM_HAT_INDEX:
            _, y = event.value
            if y != 0:  # y=+1 up, y=-1 down (varies by clone)
                self._strum("up" if y > 0 else "down")


if __name__ == "__main__":
    def _print(evt):
        print(f"[{time.strftime('%H:%M:%S')}] {evt}")

    g = Guitar(on_event=_print)
    print(f"Connected: {g.connect()}")
    print("Press frets and strum — Ctrl+C to exit.")
    g.run()
