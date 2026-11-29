# Drum (DRUM mode)

v11. Drum-driven lighting is **DRUM** mode. It replaces "MASTER off = drum flash" from earlier versions.

## The DRUM button

The blue **DRUM** button sits beside **MASTER** in the top bar (0.05 band profile; the Generic profile has no drum flash, so no DRUM button).

| MASTER | DRUM | Drum lights | Lights left out of DRUM |
| --- | --- | --- | --- |
| on | off | the Autopilot / show | the Autopilot / show |
| on | on | dark, flashed by drum hits | the Autopilot / show |
| off | off | off | off |
| off | on | off (no drum flash) | off |

- **Drum lights** are every light except the ones left out of DRUM mode.
- A hit opens its lights onto the playing look: each light shows its colour (or pixels, gobo, shutter) from the Autopilot, scene or show at that moment. DRUM never sets a colour of its own.
- **DRUM off: drum hits do nothing** to the lights.
- **MASTER off is a blackout**: everything is dark but the kick light, and drum hits do nothing.
- While DRUM is on, the drum lights have a blue outline on the stage view.
- The Autopilot keeps running under DRUM: the drum lights show its colours on each hit, and the lights left out keep playing it.

Map DRUM to a pedal or a pad like any other action: MIDI learn `drum_toggle` (or `drum_on` / `drum_off`). Claude: `set_drum`.

## The kick light

- MASTER off: stays on, in the scene's colour (as before).
- DRUM on: flashed like every other drum light, in the scene's colour.
- Left out of DRUM: stays lit under the Autopilot.
- MASTER off with DRUM on: stays on (no drum flash with MASTER off).
