# Haze

v12.1. Every haze control is in one place: **Perform › Haze** and the yellow **HAZE** button in the top bar. Scenes, shows, the Autopilot and Flash FX never set haze (rule 5): only these controls do.

## The HAZE button

Beside MASTER, DRUM and BLACKOUT. **Yellow** while haze is active, a dim yellow outline when it's off. The box shows what the machine is doing:

| Shows | Means |
|---|---|
| `0:42` | Auto: time to the next pulse |
| `ON 0:03` | Auto: a pulse is firing, on-time left |
| `41 %` | Manual, at that level |
| `BOOST 0:03` / `BOOST` | Boost: time left (or held) |
| `REST 0:25` | Resting after the longest run |
| `WARM 0:40` | Warming up after the app started |
| `OFF` | Off |

- **Tap**: haze on in the default mode (the rig's tap / start-up mode; Auto if that's Off) or off.
- **Long-press** (or right-click): a quick menu with the Auto presets, **Less** / **More** and **Open Haze tab**, so you can change it without leaving the page you're on.
- The tooltip shows the preset in use (and "modified") and the auto-off time left.

It works under gig lock, like MASTER and DRUM: gig lock stops haze *settings* being changed, not on / off, presets, Less / More, Pulse now or Boost.

## Auto presets: quick changes for the room

The main way to run haze live. Along the top of the Haze tab, one button per preset; the one in use is lit. A preset holds the Auto pulse level, on-time and interval (and boost level / length). Every rig starts with **Light**, **Medium**, **Heavy** and room presets (**Small pub**, **Big room**, **Outdoor**, **Aircon on**).

- Tap a preset: it applies at once. If Auto is running it stays on, the countdown starts again and the next pulse uses the new settings.
- **Less** / **More** for "not enough / too much right now": each press makes the gap 15 % longer / shorter and the level 10 points lower / higher, within the machine-protection limits. A **modified** mark shows until you save it or pick a preset again.
- **Save current as…** makes a new preset from what's set now; **Update preset** saves Less / More changes into the preset in use; **Manage presets** renames, deletes and reorders them.
- MIDI: `haze_preset` (with `preset: Small pub`), `haze_preset_next`, `haze_preset_prev`, `haze_more`, `haze_less`, `haze_toggle` (and `haze_pulse`, `haze_boost` as before), e.g. on FCB1010 pedals. They work under gig lock.

## The Haze page (from 20/12/2026)

One screen, laid out for a laptop at the side of the stage (1280 px wide):

- **Header**: the machine (type · 1 ch / 2 ch · DMX address), the rig, and two chips: **Duty 10 min** (% of the last 10 min the machine was on) and **On today**.
- **Faders** down the left, 96 px wide: **HAZE** sets the level of the mode in use (Auto: the pulse level, which marks a preset **modified**; Manual: the manual level). **FAN** shows on a 2-ch machine only and sets the fan level (never under **Fan min**). Both are live: they aren't saved until you save a preset or the setting.
- **Timeline**: the last 5 min of output (yellow) and fan above idle (cyan) to **now**, the next pulse dashed, and a big countdown: **Next pulse in 0:42**, or **Pulse on for 0:03** while one fires. Output and fan levels now on the right.
- **Mode tiles**: **Off**, **Manual**, **Auto pulse** and **Boost** (press and hold; timed if a boost length is set). The one in use is yellow with **ON** and its countdown; Boost says **Ready**, cooling down or resting.
- **Presets** row: the Auto presets, **Less** / **More**, **Pulse now** (one pulse at the pulse level), then **Save current as…**, **Update preset** and **Manage presets**.
- **Settings cards**: **Auto (pulse)** (level, on-time, interval), **Fan** (2-ch only: mode, level, run-on, idle) and **Machine protection** (max on-time, rest, auto-off, pause between songs / when MASTER off or BLACKOUT / while STANDBY). **More (machine)** folds away the rest: start delay, minimum gap, warm-up, boost level / length / cooldown, which light is the haze machine, machine type and channels, lowest useful level, fan min, Test level and **Test**, manual level and start-up mode.

Every setting has a one-line ⓘ and saves as soon as you change it (backed up, refused under gig lock).

**Removed 20/12/2026: Vary and Follow mood.** Random variation (`variation_pct`) and more / less haze by Autopilot mood (`mood_link`, `mood_every`) are gone: the pulse interval is exactly what you set. An older rig file that still has them loads with them dropped (they go from the file at its next save); a change that sets them is refused.

### 1-ch and 2-ch machines, the fan (from 19/12/2026)

**Machine › Machine type** picks the haze machine's fixture type: the show's own haze types, and built-in ones marked ★ (the **Antari Z-350** is added to the show when you pick it). **Channels** is **1 ch** (haze output only) or **2 ch** (haze + fan): 2 ch needs the next DMX channel free, otherwise it's refused and names the light in the way. Both change the patch (backed up, not under gig lock). The same switch is on **Fixtures › Fixture types** for a haze type (**Haze channels**).

Antari Z-350 DMX: ch 1 haze 0–4 off, 5–255 = 1–100 %; ch 2 fan 0–4 = 20 % (the fan never stops), 5–255 = 21–100 %. Turn the SMOKE and FAN knobs fully down for DMX control. Its lowest useful level is 5 %.

The **Fan** card shows for a 2-ch machine only:

- **Fan mode**: **Fixed** (the fan level while haze is on), **Follow output** (the fan follows the haze level, never under **Fan min**) or **Pulse + run-on** (the fan level during each output and for **Run-on** seconds after, default 5 s)
- **Fan while idle**: between pulses, off, resting, auto-off, and while MASTER is off or BLACKOUT is on with the pause link on. Empty = the machine's minimum (the fan is never forced off)
- **Test** fires the haze and the fan together

Scenes, shows, the Autopilot and Flash FX never set either channel (rule 5). Blackout still leaves haze running unless **Machine protection › Pause when MASTER is off or BLACKOUT is on** is on; then the haze goes to 0 and the fan idles.

**When the app isn't there to look after it.** Quitting, updating or switching show file with the haze on sends one last frame with the haze off (the lights are left as they were), so a USB DMX interface or an Art-Net / sACN node that holds its last frame doesn't leave the machine running. If the app's engine ever stops running for 2 seconds, the same frame is sent to every output. A 0.05 node drops to its fallback look by itself.

A show from before 19/12/2026 whose haze machine was patched with the fan on a `fixed` channel (the Z-350 as `smoke` + a fixed ch 2) is upgraded once: the machine becomes the Antari Z-350 type and the fixed value becomes the rig's **Fan level** (DMX 0 = 20 %). The original files are kept in `.backups`.

### Long pulses need a yes (from 19/12/2026)

At the 18/12 gig the haze ran Auto at 100 % for 60 s every 60.2 s, so the machine was on nearly all night. Now:

- An Auto pulse (or Auto preset) that is on for **half its interval or more** isn't saved until you say yes: the Haze tab asks, Claude has to send `confirm_long_pulse: true`. Once confirmed the rig file says `long_pulse_ok: true`.
- **Less / More** never make the interval shorter than twice the on-time (unless long pulses are confirmed).
- The **max continuous on-time** counts across short gaps (under 5 s), so "on 60 s, off 0.2 s" hits it and rests.
- The status shows **Machine on: N % of the last 10 min**, and an alert (also in Claude's `get_alerts`) comes up when it's over 50 %.
- A setting outside its range is refused with a message instead of being saved as the nearest limit, and the mouse wheel doesn't change a setting you clicked into.
- Every haze change is written to the app log with who made it (`ui`, `midi`, `claude`), e.g. `haze more (midi): mode pulse, level 51 %, Auto pulse 51 % 5 s every 104 s`.

In the rig file (`haze:`), levels in %:

```yaml
haze:
  default_mode: pulse
  pulse_level: 45
  pulse_on_s: 5
  pulse_every_s: 120
  min_gap_s: 20
  warm_up_s: 60
  machine: haze
  min_useful: 12
  presets:
    - {name: Small pub, pulse_level: 25, pulse_on_s: 2, pulse_every_s: 240}
    - {name: Haze 4 Med, mode: manual, level: 41}   # v4 presets still work
```

Claude: `set_haze {preset: Small pub}`, `set_haze {action: more | less | next | prev | toggle}`, `save_haze_settings` (every setting above, and `presets`; `variation_pct`, `mood_link` and `mood_every` are refused); `now_playing` shows the preset, modified, `next_pulse_s`, `pulse_left_s`, `rest_left_s`, the on-time and `history` (the timeline's pulses and fan runs).
