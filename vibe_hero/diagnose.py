"""Vibe Hero — controller diagnostics.

Run this FIRST when your guitar arrives:

    python -m vibe_hero.diagnose

It prints every raw button/hat/axis event so you can discover your
controller's real indices, then writes a mappings.json template.

    python -m vibe_hero.diagnose --template   # write mappings.json
    python -m vibe_hero.diagnose --keyboard   # for keyboard-mode clones

If NOTHING prints when you press buttons but the guitar's dongle is
plugged in, your clone is likely enumerating as a KEYBOARD instead of
a gamepad (a known quirk of some DOYO/NBCP units). In that case run
`--keyboard`, which uses pynput to show which keystrokes the frets emit
instead.
"""

import json
import os
import shutil
import sys

from . import example_mappings_path, mappings_path

# Same SDL setup as guitar.py so diagnose behaves like the real listener.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")


def joystick_mode():
    import pygame
    pygame.init()
    pygame.joystick.init()

    n = pygame.joystick.get_count()
    print(f"Joysticks found: {n}")
    if n == 0:
        print("No gamepad found. Try: python -m vibe_hero.diagnose --keyboard")
        sys.exit(1)

    js = pygame.joystick.Joystick(0)
    js.init()
    print(f"Name: {js.get_name()}")
    print(f"Buttons: {js.get_numbuttons()}  Hats: {js.get_numhats()}  "
          f"Axes: {js.get_numaxes()}")
    if js.get_numhats() == 0:
        print("0 hats: strum will arrive as plain buttons — note the two "
              "indices it emits and set strum_up/strum_down in mappings.json.")
    print("-" * 60)
    print("Press each fret one by one, then strum up, then strum down,")
    print("then whammy. Note the numbers, put them in mappings.json.")
    print("Ctrl+C to quit, then: python -m vibe_hero.diagnose --template")
    print("-" * 60)

    clock = pygame.time.Clock()
    while True:
        for event in pygame.event.get():
            if event.type == pygame.JOYBUTTONDOWN:
                print(f"BUTTON DOWN  index={event.button}")
            elif event.type == pygame.JOYHATMOTION:
                print(f"HAT (strum/dpad)  hat={event.hat} value={event.value}")
            elif event.type == pygame.JOYAXISMOTION and abs(event.value) > 0.5:
                print(f"AXIS (whammy/slider)  axis={event.axis} "
                      f"value={event.value:.2f}")
        clock.tick(60)


def keyboard_mode():
    try:
        from pynput import keyboard
    except ImportError:
        print("Keyboard mode needs pynput:  pip install pynput")
        sys.exit(1)

    print("Keyboard mode: press guitar buttons, keystrokes shown below.")
    print("Ctrl+C (in terminal) to quit.")
    print("Note: no keyboard input layer exists yet — this only tells you")
    print("whether your unit is a keyboard. See the roadmap in the README.")

    def on_press(key):
        print(f"KEY DOWN  {key}")

    with keyboard.Listener(on_press=on_press) as listener:
        listener.join()


def write_template(force: bool = False) -> int:
    """Copy the example mapping to wherever the listener expects it.

    Writes to the resolved mappings path rather than the current
    directory, so `--template` works from anywhere.
    """
    dest = mappings_path()
    if os.path.exists(dest) and not force:
        print(f"{dest} already exists — not overwriting.")
        print("Edit it directly, or re-run with --force to start over.")
        return 1

    src = example_mappings_path()
    if os.path.exists(src):
        shutil.copyfile(src, dest)
    else:
        # pip-installed without the example alongside it: emit a bare
        # template rather than failing.
        template = {
            "buttons": {
                "green": 0, "red": 1, "yellow": 2, "blue": 3, "orange": 4,
                "strum_up": None, "strum_down": None,
                "star_power": None, "start": None,
            }
        }
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w") as f:
            json.dump(template, f, indent=2)

    print(f"Wrote {dest}")
    print("Now edit the indices to match what diagnose printed.")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--help" in args or "-h" in args:
        print(__doc__)
        return 0
    if "--keyboard" in args:
        keyboard_mode()
        return 0
    if "--template" in args:
        return write_template(force="--force" in args)
    joystick_mode()
    return 0


if __name__ == "__main__":
    sys.exit(main())
