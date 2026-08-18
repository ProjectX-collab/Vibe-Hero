# Known controllers

Mappings people have verified. Copy the block for your unit into
`mappings.json`, or add a row by opening a
[Controller mapping issue](https://github.com/ProjectX-collab/Vibe-Hero/issues/new?template=controller-mapping.yml).

| Controller | Reports as | Buttons / hats / axes | Status |
|---|---|---|---|
| DOYO wireless PC/PS3 guitar | `Xbox 360 Controller` | 15 / 0 / 6 | ✅ Verified end to end |

## DOYO wireless PC/PS3 guitar

Verified 2026-08-17 on macOS (Apple Silicon), Python 3.12. This is the
mapping in `mappings.example.json`.

```json
{
  "green": 0, "red": 1, "yellow": 3, "blue": 2, "orange": 9,
  "strum_up": 11, "strum_down": 12,
  "star_power": null, "start": null
}
```

Quirks worth knowing, because they're likely to repeat on other clones:

- **Frets are not in index order.** Yellow is 3 and blue is 2 — a naive
  `0,1,2,3,4` guess gets two frets backwards.
- **Orange is button 9**, which is left-stick click in a standard X-input
  layout. Confirmed live anyway.
- **Zero hats.** Strum arrives as buttons 11/12 (D-pad up/down in the
  X-input layout), not as hat motion. Units that do report a hat can leave
  `strum_up`/`strum_down` null and let the hat path handle strum.
- **Axis 3 free-runs** at roughly 84 events/sec with the guitar sitting
  untouched — tilt sensor or stick drift. Harmless today because axis
  events are ignored, but any future whammy or tilt work needs a deadzone
  and a change threshold, not a raw magnitude check.
- **Star power and start were never identified**, so both are null. The
  current gesture set doesn't use them.
- **Whammy is axis 2**, resting at `-1.00` and travelling to `+1.00`.
  Not read yet.
