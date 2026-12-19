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
- **STANDBY suspends DRUM** (v27): while STANDBY is on, hits never flash and the DRUM key shows hatched; it keeps its on / off state and drum flash works again when STANDBY goes off. See [STANDBY](auto-show.md#standby-v27).
- The Autopilot keeps running under DRUM: the drum lights show its colours on each hit, and the lights left out keep playing it.

Map DRUM to a pedal or a pad like any other action: MIDI learn `drum_toggle` (or `drum_on` / `drum_off`). Claude: `set_drum`.

## The kick light

- MASTER off: stays on, in the scene's colour (as before).
- DRUM on: flashed like every other drum light, in the scene's colour.
- Left out of DRUM: stays lit under the Autopilot.
- MASTER off with DRUM on: stays on (no drum flash with MASTER off).

## The Drum page (Perform › Drum)

Everything drum-related is on one page:

- **DRUM** on / off (the same as the top-bar button), with what it means right now (on, off, or MASTER off).
- **Flash time** (ms, default 120): how long a hit holds the light on, for every pad. It's set here only (pads no longer have their own time).
- **Fade tail** (on / off) and **Tail** (ms): after the flash time the light fades to black instead of cutting. A new hit during the flash or the tail starts it again at full.
- **Left out of DRUM**: tick lights, kinds (e.g. Moving heads) or groups. They keep running the Autopilot while DRUM is on and ignore drum hits, even a pad mapped to them. Saved with the rig (not the set). Default: none.
- **Test hits**: a button per drum pad, and **All drum lights**, at the **Velocity** set. Each one is a hit sent through the same route as the real pad (velocity curve, flash, energy, triggers), but **never into the tempo**, and shows in the MIDI monitor and under **Drum notes heard** as `test`. Turn DRUM on (and MASTER on) to see them flash.
- **Drum notes heard**: the last drum notes arriving, which input they were and what they did.
- **Possible ghost notes** (from 19/12/2026): between songs, a pad that keeps hitting on its own for more than 10 s goes amber (its test button, and a box with how many hits and the loudest velocity). **Ignore for between songs** stops it counting as playing (Autopilot › Between songs › Ignore inputs); it still flashes. See [Between songs](auto-show.md#between-songs). The Drum Kit's **Activity floor** column sets a pad's own floor.
- **Drum Kit**: the drummer's kit, pads, notes, Learn and which lights each pad flashes (see [MIDI and OSC](midi-osc.md)). It used to be on the MIDI page.

Settings are rig changes: saved with a backup, and locked under Gig lock (DRUM itself and the test hits still work).
