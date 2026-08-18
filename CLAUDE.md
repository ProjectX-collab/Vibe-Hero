# Vibe Hero — project context

Guitar Hero controller as physical approve/reject input for Claude Code
permission prompts.

Architecture: pygame listener (`vibe_hero/guitar.py`) + local HTTP bridge
(`vibe_hero/server.py`, port 8787) ← `PermissionRequest` hook
(`hooks/vibe_hero_hook.py`) POSTs to it and blocks. Fail-safe: bridge down
→ empty stdout → normal keyboard prompt.

## Invariants

Three properties matter more than any feature. Don't regress them:

1. **Fail open, never hang.** Any failure — bridge down, timeout, bad
   response — must end in empty stdout and exit 0, so Claude Code falls
   back to its keyboard prompt.
2. **Only a strum decides, and only with a fret held.** Frets modify a
   strum's meaning; they never answer a prompt alone. A bare strum is
   deliberately meaningless — it's the easiest accidental motion, so it
   must not approve. Red beats every other fret so a fumble can't flip a
   reject into an approve.
3. **The hook is standard-library only.** Users point a bare `python3` at
   it, not the pygame environment.

## Hook output schema

Decisions are wrapped as `hookSpecificOutput.decision.behavior`
(`allow` | `deny`), with `message` carrying the deny reason. Verified
against the [hooks reference](https://code.claude.com/docs/en/hooks),
August 2026. `emit_decision()` is the only place that knows this, and
`TestHookEnvelope` in `tests/test_decisions.py` is its canary — change
them together.

The bridge's `WAIT_SECONDS` (300) must stay below the hook's configured
Claude Code `timeout` (320), which in turn is below the 600s default for
command hooks. The bridge, not Claude Code, should decide when to give up.

## Hardware reality

Button indices vary wildly between clones, so `DEFAULT_BUTTON_MAP` in
`guitar.py` is a guess that's wrong on most units. Real mappings live in
gitignored `mappings.json`; verified ones are documented in
[KNOWN_CONTROLLERS.md](KNOWN_CONTROLLERS.md).

On the maintainer's DOYO unit specifically: it reports 0 hats, so the
`JOYHATMOTION` / `STRUM_HAT_INDEX` path in `guitar.py` is **dead code
there** — strum arrives as buttons 11/12 via `strum_up`/`strum_down`.
Don't "fix" the hat path expecting it to fire on that hardware; it exists
for units that do report a hat.

## Gotchas

- Only one process can hold the controller. Quit `python -m
  vibe_hero.guitar` before starting `python -m vibe_hero.server`.
- `PermissionRequest` hooks only fire when Claude Code actually asks. In a
  session whose permission mode auto-approves, the hook never runs and the
  bridge stays silent — that is not a bug.
- `python -m vibe_hero.guitar` prints only on strum; frets alone mutate
  internal state silently. Silence while pressing frets is expected.
- macOS needs Accessibility + Input Monitoring permission for the terminal.

## Mini-game

`vibe_hero/play.py` is a small rhythm game that doubles as the mapping
validator (`--verify`). `Game` is pure and takes `now` explicitly, so all
scoring is tested without a terminal or hardware.

`Renderer` repaints with *relative* cursor moves (step up N rows, `\033[K`
each line) and must never erase the whole screen. `\033[2J` looks fine
live but leaves a screenful of blank lines in scrollback, so a copied
session comes out padded with hundreds of empty rows — that was the
v0.2 bug. Anything printing over the neck goes through `_announce()`,
which calls `Renderer.suspend()` and holds `_screen_lock` so a prompt
can't land inside a half-drawn frame.

`server.py --jam` runs it inside the bridge via the `_idle_handler` hook,
which only ever receives input when no request is pending. Approvals
outrank the game unconditionally, and exceptions from the handler are
swallowed so a game bug can't disturb the bridge. `TestJamModeSafety`
covers all three properties.

## Testing

`python -m pytest` covers the decision logic and hook envelope with no
hardware. Anything touching input, the bridge socket, or the real hook
needs the manual checks listed in [CONTRIBUTING.md](CONTRIBUTING.md).

## Open design question

The gesture vocabulary beyond the current two (green+strum = allow,
red+strum = deny). Whammy, chords, star power, and the bare strum are all
unassigned. Keep unrecognised gestures returning `None` so the keyboard
prompt still works.
