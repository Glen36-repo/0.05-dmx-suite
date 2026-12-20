# Auto show: the Autopilot page (v3 "Ride"), Feel, FX banks

The auto show builds looks from **FX banks** for whatever rig you have, with no programming: open the **Autopilot** page, turn the **autopilot** on, and ride it with a few big controls. Claude can try looks with `preview_look` and explain what the autopilot is doing.

## The AUTOPILOT key (v15)

In the top bar beside HAZE: the name, and under it the set and the time to the next look (`LOW · 0:33`), `HOLD`, `BETWEEN` or `OFF`; a green outline while it's on. **Tap** turns the Autopilot on or off. **Long-press** or **right-click** opens a quick menu: LOW / MID / HIGH, Auto mood, Hold, Next look, and Open Autopilot page. It works under gig lock, like the page's own controls.

## The Autopilot page

- along the top: **Autopilot** on/off, mood **LOW / MID / HIGH** (or **Auto mood**: it follows the energy), **Hold**, **◀ Previous**, **Next look ▶**, and the energy bar
- the layout strip shows what the lights are doing
- **Move FX**, **Colour FX** and the **Palette** bank across (v12.1: the Flash FX moved to Override buttons and MIDI; the page uses the whole width of the window, so a wider window shows more tiles per row, and the palettes wrap to the panel's width and run down the page, never sideways (v14)); tap one to use it now. The type running now is **green**. Tiles are smaller than before (v7) so more fit on screen; on phones and touch screens they stay finger-sized
- **Palette bank** (v7): a tile per palette (the seven built-ins and your own), as wide as a Colour FX tile (v15): its colours along the top, the name on one line (hover for the full name), then **L M H**, lit for the sets it plays in. Tap to play it now; it's excluded and kept just like FX types (below)
- **L M H on every tile** (v22): Move FX, Colour FX (and your duplicates) and palette tiles all show **L M H** bottom left, lit for the sets (LOW / MID / HIGH) the Autopilot may pick them in. **Tap a letter** to switch that set on or off for the tile: it saves at once, can be undone, and doesn't play the tile or open its settings. It's the same setting as the **Moods** ticks in the settings panel. All three off means the Autopilot never picks it (you can still tap the tile to play it). If a set ends up with no Move FX (or no Colour FX, or no palette) on, the Autopilot plays any of that bank that isn't excluded and says so above the banks. Under gig lock the letters show but can't be changed
- **Feel**, **Darkness** and **Head trim** (v15) sit as three cards side by side under the banks (one above the other on a narrower window or a phone)
- **Layers** (v7) under the energy bar: Move FX, Colour FX, Palette and Darkness, each with when it next changes. Tap one to **lock** it: it holds while the others keep changing (replaces Lock palette)
- **Exclude…** leaves types and palettes out of the autopilot: tap Exclude…, tap the types (they turn **red**, priority 0), then **Done excluding**. Tap a red type again in Exclude mode to put it back at the priority it had. Excluded types stay on the page and still play when you tap them; the autopilot, **Re-roll** and **More like this** never pick them. They're saved in the rig file, so they stay out for every show on that rig, and this works under gig lock.
- **Hold a type down** (about half a second) **or right-click it** for its **settings** (v8, below). The small number on the right of each tile is its **priority**: tap the number to step it 1 → 2 → 3 → 4 → 5 → 1 (it doesn't play the tile). A dot top left means the tile has settings changed from the defaults
- **Feel controls**: speed, fade, fan, size, shift, for everything or per bank
- the **Haze** controls are here too, but they're separate: the auto show never touches haze
- **Why did it do that?** lists the autopilot's last decisions with the reason for each
- **Lights in the auto show**: how each light is used; change one or leave it out
- **Learn**: tap Learn, tap any control, then hit a pad or press a pedal: it's mapped and saved
- **Autopilot settings** (folded, v7): layer timing and between songs, saved with the rig

## FX settings (v8)

Hold or right-click a Move or Colour FX tile (or a palette) for its settings on this rig. Only what you change is saved; **Reset to defaults** clears it.

- **Darkness**: **Follow** (the Darkness value, as before), **Exempt** (always plays fully lit, e.g. Static palette or Candle) or **Reduced** (only part of the Darkness value: at 50 %, Darkness 80 % darkens it like 40 %). A Move FX's setting applies to its heads' colour; a palette's to the whole look while it plays.
- **Settings**: the effect's own (speed / period, size, spread, mirror, direction …). Empty = the bank's default, shown greyed in the box.
- **Priority 0-5**: how often the autopilot picks it. Still random, but a 5 comes up about five times as often as a 1 (default 3). 0 = excluded (red). It applies after the look quality, contrast and no-repeat rules and your ratings, so a type can't follow itself and a 5 lands a little under five times a 1 in practice. While every tile in a bank is at the same priority the autopilot picks as before (best fit for the mood).
- **Moods**: LOW / MID / HIGH it can run in (the same as the tile's **L M H**, v22). **Min / max time on screen**: how long a look with it stays (within the mood timer).
- **Preview 10 s** plays the running look with this type (or palette) in it, then goes back. Not under gig lock.
- **Duplicate** makes a **variant**: its own tile next to the original ("Fan out / in 2", rename it in the panel) with its own settings, priority and darkness, so a slow wide Fan and a fast tight Fan can both run. The autopilot picks it as its own type but never straight after its original (or the other way round). Variants can be played, mapped with Learn and deleted; the built-in types can only be excluded.
- Under **gig lock** the panel shows the settings but can't change them; Exclude mode still works.

In the rig file (format 8):

```yaml
autopilot:
  fx:
    fan: {priority: 4, darkness: exempt, moods: [mid, high], min_s: 20, params: {period_s: 8}}
    police: {priority: 0, restore: 4}    # excluded; restore = the priority it goes back to
  variants:
    fan_v1: {of: fan, name: Fan slow, params: {period_s: 14, size: 0.4}}
  palette_settings:
    ice: {priority: 0}
    white: {darkness: exempt}
```

Claude: `get_fx`, `save_fx`, `set_fx_priority`, `duplicate_fx`, `delete_fx`.

## The autopilot

It picks a Move FX + Colour FX + palette + ride settings and changes them on a timer that depends on the mood (60 s low, 40 s mid, 20 s high, give or take 20 %). It never repeats one of the last few looks, and each new look contrasts with the last (look quality rules).

- **Energy** comes from your MIDI only (no microphone): how many hits a second on inputs with the `activity` role, and how hard. Any instrument can drive it (give a keyboard or pad controller the roles). From 20/12/2026 there are two:
  - **mood energy** (the long bar): hits a second weighted by what they are (kick and snare 1, hi-hat 0.5, tom 0.6, cymbal 0.4, any other input 1), a soft hit half of a full one, over **full rate** (`autopilot: energy: full_rate`, default 8). It sets LOW / MID / HIGH. At the 19/12 gig a normal groove (hi-hat 8ths at full velocity) pinned the old energy at 100 %
  - **song energy** (the short bar, Drum mode): how hard the band plays against this song's own groove, learned over its first 8 bars and then following slowly. The tick at 60 % is the groove; full is half as hard again; a breakdown drops under 30 %. Builds and breakdowns come from it (none until the groove is learned). Beside it: hits a second, the groove and fills held back by the fill + crash cooldown
- **Mood** follows the energy unless you set it with a button or pedal (MIDI action `mood`, mood: low / mid / high / up / down / auto); with no drum MIDI it's manual
- a **drum fill then a crash** changes the look early (Drum mode only). From 20/12/2026 a fill is toms and snare only, faster than the song's own toms and snare by half again, with at least two tom hits; the crash must be a cymbal named or zoned **crash** (a ride, bell, splash, china or hi-hat never counts; an unnamed cymbal does). After one, the next waits out a cooldown: 4 bars once a tempo is known, else 8 s (`autopilot: fill: cooldown_bars / cooldown_s`). Fills held back by the cooldown are counted on the Autopilot page and in `autopilot_status` (`groove.fill_suppressed`). At the 19/12 gig an ordinary groove met the old rule nine times in 1.5 s
- a **build** (energy climbing) gets faster, bigger looks; a **breakdown** (energy falling) gets slower, sparser ones
- **MASTER off**: the rig is dark (the kick light stays on) and the autopilot waits. With **DRUM** on the autopilot keeps running: the drum lights show its colours on each hit and lights left out of DRUM keep playing it
- picking a show, scene or look by hand turns the autopilot off

### Layer timing (v7)

A look has four layers: **Move FX**, **Colour FX**, **Palette** and **Darkness**. (v11: there's no Drum FX layer any more.)

- **Together** (default, as before): all four change at once on each look change.
- **Staggered**: each layer runs its own clock, so something is always changing and there's never a hard cut. In Autopilot settings, set each layer to change every so many **seconds**, every so many **looks** (a look is the set's time: LOW 60 s, MID 40 s, HIGH 20 s), or only on a **new song** or a **new set**. **Spread** (± %) varies each interval at random so the layers don't line up again.
- Every single-layer change still passes the look quality rules (no clashing combinations, contrast with what's playing, no banned or recently played looks).
- **Lock** a layer by tapping it on the page (or the `autopilot_lock` pedal action with `layer: move | colour | palette | darkness`): it holds while the rest keep changing, in both modes. The old `palette_lock` action locks the Palette layer.
- Events still change the look at once: a fill and crash, a build or breakdown, **Next look** (the layers on a clock), a new song (all but **new set** layers), a new set (all but **new song** layers).

### Changes keep the FX moving (v10)

A change that keeps the Colour FX (a new palette, Move FX, Darkness or Feel) doesn't restart it: the FX carries on from where it was, and a new palette's colours blend in over the fade. Only a new **Colour FX** crossfades, and for at most 2 s or one bar (`autopilot: crossfade_cap_s`), or cuts on the next beat (`crossfade_cut_on_beat: true`). The same cap applies to every blend (v20). An FX whose look is a shape in time (Stack, Fill, Random fill, Bounce, Comet) never blends two copies of itself: when a mood or Feel change gives it new timing, it cuts on the next beat and carries on from where it was, so a pile never shows twice. Now playing shows when a crossfade is running. Editing an FX's settings or priority, a palette's settings or the layer timing while the Autopilot runs is applied straight away: the Autopilot stays on and the look keeps playing. Any other rig edit rebuilds the look in place. Only picking a scene, show, look or pedal by hand turns the Autopilot off.

### Between songs

**Builder** (v10): choose **Generated** for the gap look, Walk-on or Walk-off and build it from the FX tiles: **Static** (the palette's colour, heads parked on the kit) or **Moving** (the Colour FX and Move FX you pick), the palette, speed and fade. Only FX the rig can run are offered; haze is never touched. **Preview** plays it for 10 s, then goes back.


No `activity` hits for the **no activity time** (4 s) = the song has ended: the lights fade to the **between-songs look**. A count-in (evenly spaced hits on an input with the `count_in` role, e.g. sticks or the hi-hat pedal) or the first hit = the song is starting: straight back into the show. **Walk-on** and **walk-off** looks play from their buttons, or when a setlist starts and after its last song. A badge shows **Between songs** and the time since the last hit.

**Between songs** on / off is the switch at the top of the Autopilot page, right of the energy bar (v12.1; lit when on). Off is for continuous, DJ-style sets. It's saved with the rig, works under gig lock like MASTER and DRUM, and can be put on a pedal (MIDI action `between_toggle`).

**Drum mode** (from 20/12/2026) is the switch beside Between songs. On, the kit drives the Autopilot: tempo, song start / stop (the gap timer above), energy, fills and builds, and a due look change waits for the next bar once a tempo is known. Off, it's a plain Autopilot: each layer changes on its own timer at the mood you pick, and drum hits change nothing (they still flash the drum lights under DRUM: Drum mode and the DRUM button are separate). A show with drum inputs starts with Drum mode on, one without starts with it off; the switch saves with the rig (`autopilot: drum_mode`), works under gig lock and can go on a pedal (MIDI action `drum_mode_toggle`).

With Drum mode off nothing tells the Autopilot a song has ended, so Between songs is by hand: the **Between look** button (shown while Between songs is on; MIDI action `between_look`) plays the between-songs look and holds it until you press it again or **Next look**. With Drum mode on it works too, and the next song's first hits also end it. Switching Between songs off always ends between songs (a walk-off look still holds until Next look or the next song).

The rest is in **Autopilot settings › Between songs** (v7, saved with the rig; v15: a card beside the **Layers** card, its fields in two columns and the between-songs look picker inside):

- **No activity time**: how much silence ends a song (default 4 s)
- **Min song length**: a gap in the first part of a song doesn't end it (default 20 s), so a quiet intro or a stop doesn't count
- **Song start**: the **first hit**, or a **count-in only** (then a stray hit while talking does nothing), and how many **count-in hits** (default 4)
- **Fade in / Fade out** of the between-songs look (empty: the LOW fade in, the song's own fade out)
- **Ignore inputs**: inputs that don't count as playing (a pad tapped while talking, the FCB1010)
- **Activity floor** (from 19/12/2026): hits softer than this velocity (default 20) aren't playing. A pad or input can have its own (Drum Kit › **Activity floor**, or the input's `activity_floor`); empty uses this one
- **One-pad hits to start a song** (from 19/12/2026, default 4): one input on its own needs this many hits within 3 s to start a song or keep one going. Two inputs together (kick + snare) or a count-in always do

**Ghost notes** (from 19/12/2026): a trigger that sends stray notes (crosstalk, a loose cable, a pad set too sensitive) kept resetting the gap timer at the 18/12 gig, so the between-songs look never came in. Under the energy bar the Autopilot page now shows **Gap timer reset by Tom 3, vel 14, 2 s ago · 3 s to go**, so you can see which input is keeping the song going. Between songs, an input that keeps hitting on its own for more than 10 s is flagged amber on the **Drum** page (test button and a box) and on its **MIDI** page tile. **Ignore for between songs** in the Drum page box adds it to Ignore inputs (backed up; works under gig lock); its hits still flash the drum lights. Claude sees the same in `autopilot_status` (`between`).
- **Between-songs look**, **Walk-on**, **Walk-off**: a generated look (default) or **any of your scenes**. A scene plays exactly as you made it: no Darkness and no layer timing. MASTER and haze work as always

### STANDBY (v27)

The magenta **STANDBY** key sits in the top bar beside DRUM. It plays a chosen look over everything the show is doing (pre-show, a break, post-show, a fault) and stays on until you turn it off.

- **Tap**: the default standby slot on / off. The key shows the slot and the time on, e.g. `STANDBY · Break · 4:12`; off it says `STANDBY` (dim outline).
- **Long-press or right-click**: the quick menu: the 4 slots (★ the default, ▶ the one playing), Off, the fade times and **Edit**. Picking another slot while on crossfades straight to it.
- **4 slots**, saved with the rig: Pre-show, Break, Post-show, House by default. Each plays **any of your scenes** or a **generated look**, picked exactly like the between-songs look. It plays as authored: no Darkness, no layer timing, no Autopilot changes.
- **STANDBY needs MASTER on**: with MASTER off it's dark too (the key shows "needs MASTER"), but the kick light keeps its MASTER exemption and shows the standby colour. BLACKOUT wins over it.
- **DRUM is suspended** while STANDBY is on: hits never flash. The DRUM key keeps its state and shows hatched; drum flash works again the moment STANDBY goes off.
- **Nothing ends it by itself**: drum hits, a count-in, the between-songs gap, setlist Next and MIDI song starts leave it on. Song starts don't send setlist gear messages (Monitor › MIDI out notes "not sent"). Only the key, the quick menu, the MIDI actions, Claude or the API turn it off.
- **The Autopilot waits underneath**: mood, set, palette and a held Look are kept and its clocks stop. **On exit: Resume previous look** (default) fades back to what was playing; **Next look** fades to a new one.
- Still applied: grand master and subs, head limits, exclusion and room zones, intensity curves. Haze is never touched; the Haze tab's **Pause while STANDBY** link (off by default) pauses it.
- A **STANDBY** badge shows over the stage view and in the 3D window's status bar while it's on.

**Settings**: the **STANDBY** tile on the Autopilot page's Moments card (tap = on / off, **Edit** = the settings): each slot's name and look, the default slot, **Fade in** (2 s) / **Fade out** (3 s), **On exit** (Resume previous look / Next look) and **Start-up** (Autopilot LOW, or **Start in STANDBY**: the default slot comes up once DMX output connects). Saved with the rig (`standby:` in the rig file). Under gig lock the key, the menu and the MIDI actions still work; the settings are refused.

MIDI actions: `standby_toggle`, `standby_slot_1` … `standby_slot_4` (off → on with that slot; on with another slot → swap; on with the same slot → off).

Claude: `set_standby {on, slot}` (works under gig lock, like the key) and `save_standby_settings {slots, default, fade_in, fade_out, on_exit, startup}` (refused under gig lock); `now_playing` and `autopilot_status` report `standby`, `standby_slot`, `standby_name`, `standby_scene`, `standby_for_s` and `drum_suspended`. API: `GET /api/standby`, `POST /api/standby` (`set`, `slot`, `settings`).

### Control priority

Highest first: **1** blackout, **2** MASTER off (a blackout but the kick light), **3** STANDBY (v27), **4** DRUM (drum lights flash on hits; v11), **5** Flash FX and Override buttons, **6** hold (the look stays, the autopilot stops changing), **7** between songs / walk-on / walk-off, **8** the autopilot or the running show. The order is kept in one place in the engine (`engine.PRIORITY`). Pedals: `autopilot`, `hold`, `standby_toggle`, `standby_slot_1`–`4`, `look_next`, `look_prev`, `mood`, `walk_on`, `walk_off`, plus `autopilot_fx`, `autopilot_palette`, `exclude_palette` (v7), `autopilot_lock` (v7, `layer:`), `palette_lock` and the faders `feel_speed`, `feel_fade`, `feel_fan`, `feel_size`, `feel_shift`.

Set `release_fade_s` in the rig file (e.g. `0.5`) and letting go of a higher level fades back to the one below (MASTER back on, blackout off, a held Flash FX) instead of cutting.

### Settings (rig file)

```yaml
autopilot:
  moods: {low: 60, mid: 40, high: 20}
  variation: 0.2
  no_repeat: 4
  fade: {low: 4, mid: 2, high: 0.5}
  palettes: [warm, cool, band]
  timing: staggered                     # v7: together (default) or staggered
  layers:
    move: {every_s: 30, spread: 20}
    colour: {every_looks: 1}
    palette: {on: song}                 # song | set
    darkness: {every_s: 12, locked: false}
  between:                              # v7 (older shows had gap_s / count_in / talking here)
    on: true
    gap_s: 4
    start: first_hit                    # or count_in
    count_in: 4
    min_song_s: 20
    fade_in: null                       # null = the LOW fade
    fade_out: null                      # null = the song's fade
    ignore: [fcb_pad_1]
    look: {colour: static, palette: white, move: kit, feel: {speed: 0.5}}   # or {scene: talking}
  walk_on: {scene: intro}               # a generated look or a scene
  palette_settings: {ice: {priority: 0}}   # v8: palettes the autopilot never picks (see FX settings)
```

Show file format 8 (v8) moves format 7's `auto: exclude_fx` / `exclude_palettes` to priority 0 under `autopilot: fx` / `palette_settings`, renames the bank ids `sweep` / `sweep_dark` to `dir_wave` / `dir_wave_dark` wherever a look, preset or rating names them, and moves MIDI / kit triggers for Chase hit and Rig split hit to Colour hit (with a note in the log). Show file format 7 (v7) moves `gap_s`, `count_in` and `talking` into `between:` (`talking` is its `look`). Older shows upgrade once when opened, with a backup; a comment on those three lines doesn't move with them.

Every decision (time, energy, mood, look, why) is saved per gig in `logs/decisions-YYYY-MM-DD.jsonl` in app data; Claude reads it with `autopilot_status`.

## Looks (saved looks, v15; were Presets)

A saved look (a preset) is FX + palette + Feel settings. The **Looks** card on the Autopilot page has three parts:

- **Playing now**: a chip for Move, Colour, Palette and Feel naming what's playing, each with a padlock. Lock what you like and press **Re-roll unlocked** for a new look that keeps the locked parts. **More like this** offers four variations.
- **Saved looks**: a tile per look (its colours, name and Move · Colour). **Tap a tile to hold that look**: the Autopilot stops changing the look until you exit. The tile turns amber with ▶, **PLAYING** and a timer; the banner turns amber (`Holding "Band groove" · 1:12`); the top-bar AUTOPILOT key turns amber and reads **LOOK** / the look's name on every page. Tap another tile to swap straight to it. **⋯** has Update with now, Rename, Save as a scene, Add to setlist and Delete. **+ Save this look** saves what's playing. Six starter looks come with the app and work on any rig.
- **Moments**: Walk-on, Walk-off and Between songs, with what each plays. Tap Walk-on or Walk-off to play it; **Edit** opens its builder in Autopilot settings.

**Exit a held look** with any of: **✕ Back to Autopilot** in the banner, tapping the playing tile again, tapping the top-bar key, **Next look ▶**, picking LOW / MID / HIGH, the **Hold** button or pedal going off, or a pedal mapped to `look_exit`. **Hold** in the banner sets how long it holds: **Until I exit** (default), **This song** (exits at the next between-songs gap, then the between-songs look plays) or **1 look** (the set's look time).

If the Autopilot is **off** when you hold a look, exiting puts back what was playing before (the show and set, the scene, the look, or the static look) and the Autopilot stays off; the banner's button reads **✕ Exit look**. Picking a show or scene by hand also ends the hold.

Holding and exiting work under gig lock (a performance control). MASTER, DRUM, haze and the safety rules are untouched by a held look. Claude can turn the Autopilot on or off (`set_autopilot` with `on`) and hold or exit a look (`set_autopilot` with `look` / `hold`; `autopilot_status` shows `held_look`, `held_for_s`, `hold_mode`), but not under gig lock.

- in a show, a step can be a preset: `{preset: verse_blues, hold_s: 30}`
- in a setlist, a song can be a preset (`{name: Intro, preset: calm_warm}`), or the autopilot playing only some presets: `{name: Encore, presets: [band_groove, fire_wave], mood: high}` ("only these looks for this song")
- MIDI action `preset` (preset: verse_blues) plays one from a pedal (the Autopilot carries on); `look_hold` (preset, mode) holds one, `look_exit` goes back

A saved look's **⋯ › Save as a scene** writes it as a normal scene to edit in the scene builder (to keep what's playing as a scene, **+ Save this look** first).

## The Review page

At rehearsal, go through the looks the rig can do (filter by mood, moves or colours, palette): **👍**, **👎**, or **Ban**. Liked looks come up more, disliked less, and banned looks are never used again by the autopilot or the generator. **Auto-advance** steps through on its own every few seconds. On the Autopilot page, tap a line under "Why did it do that?" to open that look here. Ratings are kept in `ratings.yaml`.

## The generator

Below the review list, the generator makes normal, editable scenes and shows from the same FX banks, for the rig you're on:

- **Generate scenes:** a mood, a style (rock, ballad, acoustic, opera, dance), a palette and how many
- **Generate a show:** verse (low) / chorus (high) / bridge (mid) steps with fades, a scene per section
- **Starter show per song:** for each song in a setlist, from its `mood` and `bpm` (8 bars a section)

Every generated scene passes the same checks and rules as one you'd make by hand, and carries a `generated:` note with the seed and settings. The same seed always gives the same files; Claude can generate too ("make me five moody blue scenes for the slow songs") and then refine them.

## How the lights are sorted

Every light is put in a class by what it can do:

| Class | What | Gets |
| --- | --- | --- |
| head | moving heads | Move FX, and the look's colour |
| wash | single-colour lights (pars, washes, colour-only heads) | Colour FX |
| pixel | pixel bars | Colour FX, pixel effects (bounce, comet, fill) |
| strobe | white-only lights, blinders | white at part level, Flash FX |
| effect | colour-wheel or gobo lights with no colour mixing | the look's first colour |
| kick | lights MASTER doesn't touch (0.05: the kick light) | never: they keep their own rules |

Haze is never part of the auto show. A new light joins as soon as it's patched. To change a light's class or leave it out, add to the rig file:

```yaml
auto:
  classes: {wash_3: strobe}
  exclude: [wash_4]
```

FX types the autopilot never picks are priority 0 in `autopilot: fx` (v8; the Exclude… button writes it).

## The banks

**Move FX** (heads, inside the head limits and outside their zones): pan sweep, tilt sweep, circle, figure 8, fan out/in, swim, float, centre/kit (a head point tagged `band`), random positions (a new random spot per head each period round the centre, moving dark; set **points** to jump between saved points only), crossfire, audience sweep, ballyhoo, mirror sweep (crossfire and mirror split the heads at the stage centreline, v8; if every head is on one side of it, by their own middle).

v8 adds:
- **Fly-out**: from the kit out to the audience (left heads left, right heads right), hold, back.
- **Converge / split**: the heads meet on the kit (then the singer, alternately), hold, split to the sides, hold.
- **Beat stabs**: a new spot on every beat (or every snare hit: setting **on**).
- **Pendulum**: pan swings, the beam rises at each end, fastest through the middle; mirrored.
- **Spiral**, **Square / triangle / star** (setting **shape**), **Lissajous search** (a slow wander that never quite repeats: LOW, between songs).
- **Tilt nod**: quick tilt dips on the beat while pan drifts. **Sky scan**: up into the ceiling, sweeping wide and crossing. **Contrast**: one head a circle, the next a figure 8 at another speed.
- **Position**: hold on a saved point (one for all heads, or one each), with optional drift.
- **Point tour**: round a list of saved points: in order, ping-pong or random (no repeats); hold (seconds, or beats with a tempo) and eased travel; **dark while travelling**; heads **together**, **offset** (each a step behind), **mirrored** (points named `…_l` / `…_r` swap sides at the centreline; no partner = together) or **per head** (own lists); **stagger**.

v25 adds:
- **Searchlight** (LOW / MID): glides lit from one random spot to the next (eased in and out), then holds still for **hold** of each step (0.45 by default), and glides on. The spots fall round the centre inside the Move master size. Unlike **Point tour** it needs no saved points and never travels dark; unlike **Random positions** it never moves dark.
- **Beat step** (MID / HIGH): snaps between fixed spots round the centre (**steps**, 4 = a diamond: up, right, down, left), one step every 2 beats (or the period without a tempo), still between. **Spread** (Feel fan) puts the heads on different spots of the same round. Unlike **Beat stabs** it needs no kit / singer / audience points.
- **Can-can** (MID / HIGH, 2+ heads): a tilt sweep with odd and even heads (left to right on stage) in opposition, half a cycle apart; pan stays at the centre (plus the head trim's width). In the scene builder it's `tilt_sweep` with **alternate** on.

Bug run 09/12/2026 adds:
- **Random positions moving** (LOW / MID / HIGH): the heads drift lit and never stop, on a smooth curve through random spots, passing through a new spot every **period** (time per spot, 2 s by default; 0.5–10 s). Unlike **Random positions** it never moves dark or holds; unlike **Searchlight** it never eases to a stop. **Low mood time per spot** (5 s) is used when the Autopilot plays it in a low-mood song. **Beats** (0 = use the time): one spot every n beats on the tempo (low mood: every 2n). **Spread** 1 = each head its own path; **mirror**: one path, right heads mirrored. **Points** (or tags): only those saved points. The spots fall round the centre inside the Move master size; Feel speed scales the time per spot. If a hop is faster than a head type can travel (its **move speed** in the fixture type), that hop is shortened so the real head keeps up with the 3D view. Head trim, limits and room zones still apply.

v9 adds **stage space** for calibrated heads (see [Calibrating moving heads](calibration.md#effects-in-stage-space)): the setting **space** is **auto** (stage on calibrated heads, else head), **head** (pan / tilt, as before) or **stage** (shapes and directions in metres in the room, the same on every head however it's mounted). And **Follow**: the heads travel together along a path through your stage points (a leg every **beats**), or track a live target Claude sets; it needs a calibrated head.

The kit, singer and audience sides come from your saved points: a point picked in the FX settings, else one called `kit` / `drum_kit`, `singer`, `audience_l` / `stage_l`, `audience_r` / `stage_r`, else one tagged `kit`, `singer`, `left`, `right`, else a default spot. Beat-based moves follow the e-drum or tap tempo. Set up Position and Point tour in the FX settings panel (point dropdowns and lists) and **Duplicate** for more versions ("Position: singer", "Tour: audience sweep"). A Position or Point tour whose points aren't on this rig is greyed out; a missing point in a list is skipped (the show check says so).

**Colour FX:** static palette, rainbow, colour chase, chase in, chase out, carousel, sparkle, twinkle, colour fade, split, wave, pulse, random flash (pulses of light through random bits of the rig, several at once, each fading out); pixel bars: bounce, comet, fill/unfill; across the layout: gradient sweep, radial (from the stage centre, v8), plasma, bars, directional wave (v8: was "directional sweep"; a band of colour crossing the rig, one direction per pass: left to right, right to left, top to bottom, bottom to top), directional wave, dark between (the same over black, with the rig dark between passes); themed: fire, lightning, police.

v8: every Colour FX takes its colours from the playing **palette**: rainbow goes round the palette's colours (blending smoothly), lightning flashes a palette colour each burst, fire flickers between the palette's colours from darkest to brightest, police swaps the palette's first two. **Twinkle** is a starfield: palette-coloured points fading in and out on black. In the scene builder they keep their own colours (full rainbow, white lightning, fire colours) unless you give `colours`.

v8 adds these Colour FX, all on the palette and all darkening with black that moves with them. "Down" and "across" are over the whole rig, by where each light and pixel is on the Layout grid (top of the grid = top), so a drop runs over every light in its path:
- **Rain**: drops fall down the rig at random with fading tails (brightest colour at the head); Darkness: fewer drops, shorter tails.
- **Stack**: blocks drop one at a time and pile up from the bottom until the rig is full, hold, clear; each block the next colour.
- **Random fill** and **Random fill (mixed)**: lights or pixels pop on in random order until all are lit, then off again; one colour a fill, or mixed (a patchwork, never the same colour next to each other). Settings: scope, fill time, holds, pop, unfill, a pop per beat.
- **Directional sweep**: a colour sweeps across (left / right, centre out / in, up / down) and everything behind it stays lit; the next sweep brings the next colour over it. (The old "Directional sweep" is now Directional wave.)
- **Random flash (mixed)**, **Bounce (mixed)**, **Wave (mixed)**: a new palette colour every flash, every turn, every crest. Not picked when the palette has only one colour.
- **Ripple**: rings of colour spread from random spots. **Sparkle dark**: everything lit, random bits blink off. **Glitter**: a slow palette base with white sparkles. **Aurora / ocean**: slow curtains of colour (LOW). **Candle**: a gentle flicker per light (LOW).
- **Theatre chase** (one on, two off, crawling on the beat) and **Alternate** (odd / even swap two colours on the beat; the pair moves every 8 beats): they follow the e-drum or tap tempo.
- **Collide** (vertical / horizontal): two colours run in from opposite ends of the rig, meet at the centreline and pull back. **Collide blend**: they run through each other and the overlap shows the two mixed as light (red + blue = magenta), until the whole rig is the mix.

**Drum-reactive effects** (kick pump, snare hit, tom roll, cymbal shimmer, fill build, velocity colour) are no longer picked by the Autopilot (v11). They are still effects for scenes you build by hand (Scenes page); for drum hits lighting the rig use **DRUM** mode.

**Flash FX** (momentary; v12.1: not on the Autopilot page and never played by the Autopilot - put them on an **Override** page as **Flash FX** buttons, or on a pad / pedal):
- **Hit** (one-shot: a press plays it through; holding or letting go changes nothing): colour hit, flash and decay, **blinder hit** (full white, one short burst).
- **Hold** (runs while the button or pedal is held, stops when you let go): blinder, strobe, blackout, freeze.

MIDI pads and pedals follow the type: a Hit fires on the press, a Hold runs from press to release (a program change, which has no release, gives a Hold a short burst). Chase hit and rig split hit are gone; pads that used them fire colour hit. Map them to a pad or pedal with the MIDI action `flash_fx` (e.g. `{input: crash, action: flash_fx, fx: blinder}`): held while pressed, or for `length_ms`. They never touch the kick light or the haze, and the Flash FX blackout is not the BLACKOUT button: MASTER and haze carry on.

There's no strobe rate limit: strobe and lightning run at the rate set.

All of these are also ordinary effects in the scene builder (`move`, `palette`, `colour_fade`, `split`, `pulse`, `twinkle`, `comet`, `bounce`, `fill`, `fire`, `lightning`, `police`, `kick_pump`, `snare_hit`, `tom_roll`, `cymbal_shimmer`, `fill_build`, `velocity_colour`, `dir_sweep`, `random_flash`). In the scene builder, `dir_sweep` has **directions** (cycle, left_right, up_down, or one direction) and **gap** (the dark share of each pass); `random_flash` has flashes a second, **count** (started at a time), **tail** and **bit** (pixels per flash on a bar).

### New and changed Colour FX (v25)

- **Paparazzi** (every mood): camera flashes. Single pixels (or whole lights) flash on black, crisp and short, one at a time, each a palette colour. Feel size sets how many flash; Feel fade doesn't smear them. Darkness gates them out, and at full Darkness the rig is black. In the scene builder it's `random_flash` with `bit: 1`, `tail_s: 0.05`, `background: off`, `mixed: true`.
- **Bar mirror** (MID / HIGH, pixel bars): a pulse runs from the middle of every pixel bar out to both ends at once, so each bar is mirrored round its own centre; **bounce** brings it back in. The pulse is the first palette colour on the second (both move on with palette cycling). Feel size sets the pulse width, Feel fade (or **soft**) softens its edges. Darkness narrows the pulse and leaves the rest black (not dimmed); other lights hold the palette. Scene builder: `bar_mirror` (colour, background, pass, width, bounce, soft).
- **Directional sweep** has an **edge** setting: **hard** (crisp, the default, as before) or **soft**: the edge fades across about 15 % of the rig, and the whole edge crosses, so the hold is one clean colour. It works with every **clear** setting, follows Darkness (black sweeps stay black, never a dimmed colour) and palette cycling as before. There's no separate "Colour wipe": that's Directional sweep.

### New and changed Colour FX (v10)

- **Sound bars**: the rig as a jumping graphic-EQ meter. Each pixel bar is a band (left = low, right = high), lit from its own bottom up to its level; cells above are off. Drum hits jump the bands (kick on the left, snare and toms in the middle, hats and cymbals on the right, harder hits higher); levels fall back a cell at a time and **peak hold** keeps the top cell a moment. No drums: it jumps with the tempo; no tempo: free-running. Colours from the palette across the bands, or up each bar (green → yellow → red with that palette). Other lights are one cell stepping with the nearest band, or left out. Settings: direction (bottom / top / centre out), decay, peak hold and time, sensitivity, gradient, other lights, beats a step.
- **Stack**: each pixel bar stacks along its own pixels from its own bottom, whichever way it's mounted; other lights stack in layout columns. Drop, hold and gap are in beats (tempo and speed fader); bars run out of step. Darkness shortens the hold and lengthens the gap. v20: blocks fall at one even speed (**fall**, cells per beat; not set, a full fill takes as long as before) and every cell a block passes stays lit at least two frames, so nothing flickers over the wireless nodes. **Trail** (0–1, off by default) leaves a short fade in the cell the block just left.
- **Ripple**: rings start on a light, spread as true circles until they reach the farthest light, light every light they pass at full and fade only at the end.
- **Radial**: clear rings of palette colour on black, two at a time, travelling out from centre stage (or in), timed in beats.
- **Directional sweep**: direction **Cycle** takes the next direction from a ticked list (L→R, R→L, down, up by default; centre out and out to centre can be ticked), in turn or at random (never twice in a row); each sweep brings the next palette colour.
- **Fire**: a heat flicker that climbs the bars; on a palette of different hues each light keeps one colour and flickers in brightness, so there are no grey blends.
- The **kick light** holds its last colour through an FX's dark steps and never takes white sparkles.
- The **speed fader** changes the speed of every timed Colour FX.

## Rig size

Each item says what it needs (heads, colour lights, pixels). Only what the rig can do is offered: two pars get colour fades, pulses and splits; add heads and the Move FX appear; add pixel bars and the pixel effects appear. Switching rig re-checks straight away.

## Feel controls

- **Speed** (¼× to 4×), **fade** (how soft colour changes are), **fan** (spread across the lights), **size** (how big the movement, how wide the pixels, how dense the sparkle), **shift** (phase offset)
- each can be set for everything and per bank (move, colour) on top
- a **palette** (Warm, Cool, Fire, Ice, Neon, White, Band colours or your own) is picked from the palette bank; lock the Palette layer to keep it

## Move FX master size (v22)

One size in metres for every Autopilot Move FX, so they all draw the same size in the room. It sits under the **Move FX** heading on the Autopilot page.

- **Master size** (0.5–10 m, default 3 m): slider or type it. Double-click the slider for 3 m.
- What the size means, per FX:

| Move FX | Size is |
|---|---|
| Pan sweep, Mirror sweep, Audience sweep | the sweep's length across |
| Tilt sweep, Can-can | the sweep's length up / down stage |
| Circle, Spiral | the diameter (Spiral: its widest ring) |
| Figure 8, Ballyhoo | the width (Figure 8 is half as high; Ballyhoo 0.8 as deep) |
| Fan out / in | the spread of the heads at full |
| Swim, Float | the width of the area it wanders in (Float is as wide as Swim, only slower) |
| Crossfire | the width the crossing beams cover |
| Pendulum | the swing |
| Square / triangle / star | the width across the points |
| Lissajous search | the width of the box it searches |
| Tilt nod | the drift (the dip is a quarter of it) |
| Contrast | the circle's diameter / the figure 8's width |
| Random positions, Searchlight, Random positions moving | the area the random spots fall in (its diameter, round the centre) |
| Beat step | the diamond's width (corner to corner) |
| Centre / kit, Fly-out, Converge / split, Beat stabs, Point tour, Follow, Position, Sky scan | no size (they go to points; Sky scan sweeps the ceiling) |

- **Feel size** scales it on top (×1 at the middle, ×0.4 to ×1.6), then the head trim. Head limits and room zones always win (**limited**).
- Calibrated heads draw it exactly in the room. Other heads turn metres into pan / tilt from how far the head is from mid-stage: its 3D place (3D window, Setup) if it's set, else **Default throw** (5 m). The FX settings say **approx size** then.
- A change glides in over about a second, never a jump while lit. The 3D window shows a faint circle of the new size for 2 s.
- **Per FX** (long-press a tile, **Size**): greyed with **Master** while it follows. Type a size to make it an **Override** (the tile gets the override dot); **Use master** puts it back. **no size** on the point FX.
- **Each tile says where its size comes from**: **Master**, **4.0 m (own)** (its own size: it ignores Master) or **As before (ignores Master)**.
- Under the Master size: **Following Master: n of m Move FX**. When some don't, **Put all on Master** lists them (own sizes and As before), asks, then puts them all on Master.
- **As before** (old size settings, "As before (≈ X m)" in the FX settings): v22 kept every Move FX of an older show like that, so the Master size did nothing to them. From 09/12/2026 a show opened with them is moved onto Master (file format 21; the original backed up, and the start-up line lists the FX moved). An FX with its own metres keeps them: own metres win over Master.
- Under gig lock the Master row works (a performance control, saved a second after the last change); per-FX sizes and Set all can't be changed.
- MIDI: `move_size_master` on a CC, across the rig's MIDI range (1–6 m).
- Rig file: `autopilot: move_master: {size_m: 3.0, default_throw_m: 5.0, midi_range_m: [1.0, 6.0]}`; per FX `autopilot: fx: <id>: size: 4.0` or `as_before`. Show file format 20.

## Head trim (v14)

Fit what the Autopilot's Move FX do to the room without editing any FX. A small stage needs them narrower; a deep room needs them thrown further out to the crowd. **Head trim** sits on the Autopilot page under Darkness, with one setting for the whole rig:

- **Width** (Narrower ↔ Wider, −100 … +100): how far every moving head moves about its centre aim, from half to double.
- **Throw** (Stage ↔ Crowd, −100 … +100): moves where the heads aim, upstage or out to the audience. At full it's 3 m on a calibrated or matched head, and a tilt offset on the others.
- 0 = as the FX are written. Double-click a slider to put it back to 0; **Reset** puts both back.
- Only the Autopilot's shape Move FX are trimmed: the sweeps (Can-can too), circle, figure 8, fan, swim, float, ballyhoo, audience sweep, crossfire, mirror, pendulum, spiral, shapes, lissajous, tilt nod, sky scan, contrast and Random positions moving. Moves that go where they're told aren't trimmed: Centre / kit, Random positions, Searchlight, Beat step, Fly-out, Converge / split, Beat stabs, Follow, Position and Point tour. Nor are manual aim, stage points, or FX played from Override or scenes.
- Head limits and room zones always win. A wide or crowd setting stops at the limit or the audience zone, and the strip shows **Limited by zone**.
- Changes glide in over about a second and are saved with the rig a second after the last change.
- Works under gig lock (a performance trim, like the energy controls).
- MIDI: `trim_width` and `trim_throw` on a CC.

## Darkness

**Darkness** (Autopilot page: the middle of the three cards under the banks, between Feel and Head trim; v15) makes the show darker by putting **black into the effects**, not by dimming. From v10 it's in **perceived brightness**: 50 % looks half as bright, 25 % about ¾, 75 % about ¼ (the light kept is (1 − darkness)², the square law; `autopilot: darkness_exponent` changes it). Values saved before v10 are converted on load so shows look the same. At 0 the looks play as programmed. As it goes up, sweeps get narrower lit bands, colour cycles and palettes get black slots (50 % = colour, black, colour, black), gradients and rainbows get gaps between colours. From v8 the other Colour FX put black **into the effect** too, so it moves with it: the background goes black and each pulse (a wave crest, a comet lap, a bounce pass, a fill, a spark, a breath, a lightning burst) is the next palette colour or black. More Darkness, more black pulses; no light or bar segment stays off for the whole look. Sparkle and Twinkle simply spark half as often at 50 %. Fire and Plasma get dark patches that drift. Only a still single colour (e.g. the white for strobe lights) still gets a regular pattern of black lights that moves with the look's shift. At 100 % the rig is black.

- **Black is colour off.** Dimmers stay where they were, MASTER still owns on/off, the haze is untouched, and there's no glow: black is 0.
- The **kick light** is exempt and always plays its look. From v7 it takes the look's colour like every other light (the palette, or the colour FX running), instead of white.
- Only the **Autopilot's** looks: hand-made scenes and shows play as made. **Override** sits above it and ignores it.
- **Moving heads** keep moving while black.
- With **DRUM** on a **drum hit** flashes what the pattern has lit; black slots stay black.
- The edge between lit and black is as soft as the look's **fade** (0 = a hard cut), and every change eases in over the same fade, so a pedal sweep never steps.
- **Manual** (as before): the slider or pedal sets it; it holds until the next set change.
- **Auto** (v7): two markers on the slider bar, **Min** and **Max**. Darkness moves between them on its own, on the Darkness layer (its own clock when staggered, each look when together), spending **Time at Max** (%) of the time at Max and the rest at Min. It stays at each marker at least one Darkness-layer interval, so it never flips back and forth. Moving the slider or pedal in Auto goes back to Manual (the page says so).
- **Store for set** saves what's shown for LOW, MID or HIGH: the slider's value in Manual, or Auto with its markers and time at Max; changing set loads it.
- **Pedal:** give an expression pedal CC the `darkness` role on the MIDI page (or map the `darkness` action to it). See [MIDI](midi-osc.md).

Each layer of a look can carry its own `lit:` (0-100 %, default 100), and the autopilot renders `lit x (1 - darkness)²` (v10): a look at 60 % with Darkness at 50 % plays 15 % lit.

In the rig file:

```yaml
autopilot:
  darkness: 0                 # % at start (Manual)
  darkness_mode: manual       # v7: manual | auto
  darkness_auto: {min: 0, max: 60, time_at_max: 30, hold_s: null}   # hold null = the layer's interval
  set_darkness: {low: 60, mid: 30, high: {mode: auto, min: 10, max: 80, time_at_max: 25}}
```

## Look quality rules

The rules for a good-looking show are data, in `quality.yaml` in the show (only what you change; Claude can read and tune them):

- palettes follow colour theory and avoid muddy colours
- one busy effect leads and the other supports: never a fast chase with a ballyhoo
- each mood has its speeds (low: slow and mid; high: mid and fast), and movement and colour speeds match
- consecutive looks must change noticeably: a different movement, colour effect, or a palette at least a little way round the colour wheel

```yaml
max_busy: 1.1
busy: {ballyhoo: 1.0}
mood_speeds: {low: [slow]}
```

## Palette cycling (v12)

An effect with fewer colours than the palette (colour + background like Wave, Bounce, Comet, Fill, Bars; a pair like Split or Police; one colour like Pulse) used to show only the palette's first one or two colours. Now its colours move on through the palette at each change point, so a 4-colour palette shows all 4: A+B, then B+C, C+D, D+A. Effects that already use every colour (Colour chase, Rainbow, Static palette…) are unchanged unless Random is above 0, which shuffles their order.

FX settings panel (long-press a Colour FX tile) › **Palette**:

- **Cycle through the palette** (on by default).
- **Lock primary**: the palette's first colour stays put, the other slot cycles through the rest (A+B, A+C, A+D). Ignored when the first colour is black.
- **Random**: that share of the changes pick colours at random instead of the next in order (never the same colour in two slots, never the same pair twice running).
- **Change every**: once per effect cycle (default), or every few beats or bars.

The default for every Colour FX is the rig's `autopilot: palette_cycle` block; the panel saves only what differs.

## Lamp fades (v12)

**Lamp fades** (FX settings panel, and `filament:` on a scene layer) make a light fade like a PAR64 lamp: a quick rise (120 ms) and a slow fall (450 ms). **Warm dim** reddens the light as it goes out. It's all done in colour, never with a dimmer. On by default for the PAR FX, off for the rest.

## PAR chase and PAR bump (v12)

Colour FX for an old-school tungsten PAR rig: whole fixtures only (a pixel bar is one colour), on the beat, with lamp fades on.

- **PAR chase** (slow for Low, normal for Mid, fast for High): each light steps through the palette, all together, left / right alternating, odd / even, or round the rig.
- **PAR bump** (normal for Mid, fast for High): a group of lights (left, right, centre, back) slams on in a palette colour on the beat and fades out; the next group and colour on the next step. In DRUM mode it plays as normal (DRUM only gates the drum lights).

The Autopilot prefers the PAR palettes for them.
