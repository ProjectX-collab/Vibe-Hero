# Contributing

The most useful thing you can contribute is **a mapping for a controller
nobody has tested yet**. Clone guitars are inconsistent enough that this
project can only support hardware people actually report.

## Add your controller

1. Run `python -m vibe_hero.diagnose` and press every control.
2. Write the indices into `mappings.json`.
3. Confirm with `python -m vibe_hero.guitar` that strums and frets read
   correctly.
4. Open a [Controller mapping issue][mapping-issue] with the numbers, or send
   a PR adding your unit to `KNOWN_CONTROLLERS.md`.

Reports for units you *couldn't* get working are just as valuable — a
guitar that enumerates as a keyboard, or isn't detected at all, tells us
where the gaps are.

[mapping-issue]: https://github.com/ProjectX-collab/Vibe-Hero/issues/new?template=controller-mapping.yml

## Development setup

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

The test suite is deliberately hardware-free — no guitar, no dongle, no
Claude Code — so CI can run it. It covers the gesture → decision logic, the
`_summarize` line you read before approving, and the shape of the JSON the
hook prints. Tests needing pygame skip cleanly when it isn't installed.

## What tests can't cover

Three things need a real setup. Please check them by hand when you touch
the corresponding layer, and say in the PR that you did:

| Layer   | Manual check                                                     |
|---------|------------------------------------------------------------------|
| Input   | `python -m vibe_hero.play --verify` passes on every fret          |
| Bridge  | `curl http://127.0.0.1:8787/health` returns `vibe hero ok`        |
| Hook    | Claude Code asks to run something; a strum approves it            |

Also worth re-checking after any change to the hook: pull the dongle out
mid-session and confirm Claude Code falls back to its keyboard prompt
instead of hanging. **Failing safe matters more than any feature here.**

## Changing the decision logic

`_decide()` in `vibe_hero/server.py` is the whole gesture vocabulary. Two
rules it should keep:

- **Only a strum decides.** Holding frets changes what a strum *means*; it
  must never answer a prompt on its own. Resting a hand on the neck should
  be safe.
- **A bare strum means nothing.** Approving must cost a deliberate fret
  press, because an empty strum is the easiest motion to make by accident.
- **Deny wins ties.** Any chord containing red denies, so a fumbled extra
  fret can't turn a reject into an approve.

New gestures are welcome, but the safe direction is to leave unrecognised
chords returning `None`: the request stays pending and the keyboard prompt
still works.

## Changing the hook output

`emit_decision()` in `hooks/vibe_hero_hook.py` is the only place that knows
Claude Code's JSON schema, and `TestHookEnvelope` is its canary. If Claude
Code changes the envelope, update both together and note the version you
verified against. The current shape is
`hookSpecificOutput.decision.behavior`, per the [hooks reference][hooks].

The hook must stay **standard-library only**. Users point a bare `python3`
at it, not the environment where pygame lives.

[hooks]: https://code.claude.com/docs/en/hooks

## Style

Match what's there: standard library over dependencies, comments that
explain *why* rather than restate the code, and no new runtime dependency
without a good reason. There is no linter or formatter; keep lines under
~79 characters like the existing files.
