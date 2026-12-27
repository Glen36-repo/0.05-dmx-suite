# MIDI and OSC

Every pad, pedal, key or OSC control is a **named input** (`inputs.yaml`), defined once. The MIDI map (`midi/default.yaml`) says what each input does: pick a show or set, MASTER, blackout, flash lights from a drum pad, move a fader, haze.

## The MIDI page (v16: device tiles)

Each device is a card; each input is a **tile** showing its message (`PC 9`, `note 38`), tonight's count, its name and what it does. The legend in the page header explains the edges: **green** = does something, **blue** = does nothing, **yellow** = heard, not named yet. **Add device** and **Load a device profile…** are in the header.

- **Layouts**: the FCB1010 shows two rows of five pedals for the **Bank** picked in its card header, with the expression pedals as tall tiles whose bar follows the pedal. The drum kit shows cymbals and toms on the top row and hi-hat, snare and kick below. Any other device is a plain grid. Each card's **sort** picker shows its tiles in the layout's own order, by number or A–Z (remembered on this screen). Change a device's layout in its **⋯** menu (Grid / Pedal board 2×5 / Drum kit); the same menu has Rename device, Save as profile, Add input by hand and Delete device.
- **Tiles light up** when their message arrives: harder hits are brighter, the flash fades over about 300 ms, a held note stays lit until it's released. CC tiles move their bar and pulse. Press a pedal in a bank that isn't showing and the card switches to that bank. With reduced motion on, only the counts change.
- **Click a tile** to open the **side panel**: name (edit in place), device (pick another to move the input), **Does** as chips (✕ removes one, **+** opens the Does list with its search box), **Tonight** (count, last heard) and **All time** (count, first seen), **Learn (press it)**, **Test** (fires what it does once), **Move to…**, **Remove**, and Calibrate / + note for drum pads. On a phone the panel opens as a sheet at the bottom. Under gig lock the panel is read-only.
- **Counts**: tonight counts from when the app started or from **Reset counts** (page header, beside "Counts: tonight since …"). Reset leaves the all-time counts alone and works under gig lock.
- **Heard, not named yet** (under the cards): every message no input is yet, with a tick box, how many times and how long ago, a **suggested name** (GM drum names such as "Floor tom", or "Bank 2 · 5", "CC 4") and the **device** guessed from its channel as the lit chip (tap another, or **New device…**). **Add** puts it on that device as a tile and opens it in the side panel to set what it does (the row leaves the list as soon as you press it; it comes back with the reason if the add is refused). Tick several and press **Add ticked to <device>**, or drag a row onto a device card. **Ignore** takes a row off the list; **Clear** empties every row on the list (named inputs keep their counts). Under gig lock the list keeps filling but nothing can be added.
- **+ Listen for new** on a device card: the card turns blue with a LISTENING tag. Hit each new pad or pedal once: anything on that device's channel / port that isn't an input yet is added as a tile with its suggested name; known ones just light up; anything else goes to the Heard list. **Done**, leaving the page or 60 s with nothing new ends it. Not available under gig lock.
- **Does** lists everything an input can drive: MASTER / DRUM / BLACKOUT, STANDBY (`standby_toggle`, `standby_slot_1`–`4`, v27), the masters, haze actions, shows and songs, tap tempo, every Autopilot control, Drum flash → lights, **Tempo**, **Song start**, Flash FX, Override buttons and more. Tick more than one: a pad can flash lights *and* count for the tempo. Faders are offered only for a CC or OSC input. It saves when the list closes.
- **Send MIDI…** (v18, in the Does list): the input also sends MIDI out, e.g. the snare flashes the bars *and* sends note 38 to the HX Stomp. One row per message (up to 16): **Type** (Note / CC / Program change), **Port** (a MIDI out from Setup › Devices, such as **0.05 MIDI Out** named "HX"), **Ch**, **Number**, **Value** or **pass** (the pad's velocity or the pedal's value), and **Delay ms** after the hit (0–2000) for a short sequence. **+ Add**, ✕, drag ⋮⋮ to reorder, **Test** sends them once and lets go. A pad or pedal sends them when pressed and, when let go, a note off for each note and the off value for each CC (a program change only on press). A CC pedal counts as pressed when it leaves 0 and let go back at 0; while it's down, its **pass** messages follow it. The tile reads "Send MIDI ×3 → HX". Sends still happen under gig lock (editing doesn't). If the gear sends the same message back (a MIDI thru), the app ignores it for 250 ms so nothing loops.
- **Groups and every message heard** (folded, under the Heard list) is the v12 Seen list: groups, colours, auto-group rules and clearing rows.
- The live monitor stays underneath.

## Named inputs

Inputs live in devices, e.g. the TD-25 kit or the FCB1010:

```yaml
devices:
  td25:
    name: TD-25 kit
    channel: 10
    inputs:
      kick:  {name: Kick, type: note, notes: [36], roles: [kick, activity]}
      snare: {name: Snare, type: note, notes: [38, 40], roles: [snare, activity]}   # head + rim
  fcb1010:
    name: FCB1010
    channel: 1
    inputs:
      master: {name: MASTER, type: program_change, number: 0}
      expression: {name: Expression pedal, type: control_change, number: 7}
```

- **Type:** note (one or more `notes`), program change or CC (`number`), or OSC (`address`)
- **Channel:** 1-16 as printed on the gear, or `any`; set it on the device for every input in it
- **Port:** part of the interface's name (e.g. `H2MIDI`), on the device or one input. A port-specific input wins, so the SamplePad and the TD-25 can use the same notes
- **Velocity range:** `velocity: [64, 127]` makes only hard hits count (soft and hard hits can be two inputs)
- **Roles:** what the input is to the auto show: kick, snare, tom, cymbal, count_in, activity. Any device can carry them (a keyboard's low C can be the kick). **hat** (hi-hat, for the tempo), **tap** (a pad that taps the tempo), **darkness** (a CC, e.g. the FCB1010 expression pedal) rides the Autopilot's Darkness; `range: [0, 80]` sets heel to toe in % (reverse it for toe-down = lighter), and calibrating sets its curve
- **Shared:** two inputs can claim the same message only if both say `shared: true`; then both fire

Change a note in one place and every mapping, step scene and the auto show follow. An input that's still used can't be deleted: you're told where it's used.

On the MIDI page, the **Inputs** section lists every device. **Learn** sets an input from the next pad hit or pedal press; **+ note** adds another note (snare rim). **Load a device profile** adds a ready-made device (Roland TD-25, Alesis SamplePad 4, Behringer FCB1010, any GM drum kit); **Save as profile** keeps your device to use in other shows (`devices/` in the show).

### Calibrating a pad

**Calibrate** on a note input, pick **Quiet**, play it a few times at that strength, press **Done**; then the same for Normal and Loud. Quiet hits then count as a quarter, normal as 60 % and loud as full, for drum flash brightness and (from v3.4) the auto show's energy. Until calibrated, the velocity is used as it comes.

## Drum Kit

The **Drum Kit** section (v11: on the **Drum** page, Perform › Drum; it was on the MIDI page) is the drummer's kit, defined once: the tempo, drum flashes and trigger pads all read it.

- **Pieces and zones:** kick, snare (head, rim, cross-stick), hi-hat (closed, pedal, open), toms (head, rim), crashes, ride (bow, bell, edge), china / splash, extra pads, a tap pad. **Add piece** for anything else; ✕ removes a zone.
- **Learn:** press Learn on a zone and hit that pad: its note is stored (and taken off any other zone). **+ note** adds a second note to the same zone.
- Per zone: **role** (kick, snare, hat, tom, cymbal, tap, count-in, trigger only), **tempo weight** and **velocity floor** for the tempo (blank = the defaults), **Tempo** (in or out of the tempo), **Drum flash** (tick the lights or groups a hit opens with MASTER off, saved when the list closes, and the **softest hit %**; the kit owns these, not the MIDI map) and **Trigger** (`scene:name`, `preset:id` or `flash_fx:id`, fired by that pad, separate from the FCB1010).
- Each hit lights its row. Notes heard on the kit's channel that aren't in the kit show in amber, so a missed zone is obvious.
- **New kit (General MIDI)** starts from the GM note numbers; the menu switches the active kit; **Export** copies the kit as text and **Import** takes one from another laptop.

### Drum flash: a gate on the playing look (v7; v11 DRUM mode)

v11: drum flash is **DRUM** mode, the blue **DRUM** button beside MASTER (see [Drum](drum.md)); it used to be MASTER off. **MASTER off is now a blackout**: everything dark but the kick light, and drum hits do nothing.

With DRUM on the drum lights are dark, and a drum hit **opens** the lights it's set to for the flash time: they show exactly what the playing scene, show or Autopilot look has on each of them at that moment (its colour or chase, pixels, head position, gobo and shutter). Nothing is added: a light the look leaves dark stays dark, and Darkness's black slots stay black. So with DRUM on the drums strobe the live show. Lights left out of DRUM mode (e.g. the moving heads) keep playing the look.

- How bright: from the pad's **softest hit %** (default 60 %, so a soft hit still flashes clearly) up to full on the hardest hit, in a straight line. Calibrate the pad (above) to set what counts as soft and hard.
- Moving heads open their shutter for the hit (the look's shutter setting, else the head's normal open value).
- With DRUM off a hit does nothing to the lights.
- The kick light is a drum light under DRUM like any other (unless left out); with MASTER off it stays on. Flash FX (blinder, colour hit, strobe ...) are separate and unchanged.
- Shows from before v7 had a flash colour (show / white): it's removed when the show is opened (format 7); a white one is noted in the log.

A show from before v6 has no kit yet: its drum inputs show as **band_kit**, and the first change you make saves it as a kit (the drum inputs and their flash settings move into it; inputs.yaml and the MIDI map are backed up first). Input names stay the same, so mappings and step scenes keep working.

```yaml
kits:
  band_kit:
    name: Band kit
    channel: 10
    pieces:
      snare:
        name: Snare
        zones:
          head: {input: snare, notes: [38], role: snare, flash: {fixtures: [bars], length_ms: 120}}
          rim: {input: snare_rim, notes: [40], role: snare}
active_kit: band_kit
```

## Tempo from the drums

With the rig's tempo source on **Drums** (Monitor › Tempo, or the rig editor), the lights follow the drummer: every hit on a drum role counts (kick, snare, hat, toms, cymbals, weighted), soft ghost notes don't.

**The drums alone set the tempo** (v26.2): just play. Once the kick and snare hold a steady tempo for 8 beats (about 2 bars), it locks (seed: **groove**). It reads the tempo between **Slowest BPM** and **Fastest BPM** (70–180), so a half-time groove at 140 reads 140, not 70, and a ballad at 72 isn't doubled by its eighth hats. A fill on its own never sets it. When the drums stop for more than 2 s (or it stays lost), the next groove sets it again: songs back to back at different tempos each lock with nobody touching anything, and there's no glide from the old tempo.

A tap (the FCB1010's tap button, a pad with the `tap` role, or Tap on the Monitor) or a count-in (4 even hits on a `count_in` pad, e.g. the hi-hat pedal, after 2 s quiet) still works and wins straight away. Untick **Seed from the groove** to need a tap or count-in as before. After it's set it holds steady: it moves only when the band is clearly faster or slower for 4 beats, then glides; a big change has to hold for 8 beats. In fills and breakdowns, or when the drums stop, it carries on at the last tempo.

The **Tempo** pane on the Monitor page shows each hit by drum against the beat grid (bar lines thicker), the raw tempo and the one the lights follow, the confidence and where the seed came from. Until it locks, **Waiting for** says what it still needs: "drums", "no kick/snare in window", "confidence 0.31 < 0.4" (the playing isn't steady enough yet) or "8 steady beats (3 so far)", with the candidate tempo. **Settings** has every number live: **Tempo from the groove** (Seed from the groove, Slowest BPM, Fastest BPM, Steady beats to lock; the fastest must be at least 1.5 × the slowest), then the tracker (deadband, hold beats, jump, lock range, window, weights, velocity floor, confidence); Save to rig keeps them.

## The MIDI map

An input may have several entries (v15), one per action; they all happen when it's pressed or hit. The MIDI page's **Does** column writes them.

```yaml
mappings:
  - {input: master, action: master_toggle}
  - {input: snare, action: flash, fixtures: [bars], length_ms: 120, min_level: 0.6}   # min_level: softest hit
  - {input: expression, action: grand_master}
```

Mappings written the old way (`{type: note, channel: 10, number: 38, ...}`) still work. When a show folder from an older version is opened, they're turned into named inputs once, with a backup.

**Raw mappings (v26).** An entry still written the old way (tied to a message, not a named input) shows on the MIDI page in its own **Raw mappings** card: "Raw: Note 40 ch 10 → Flash · bar_1, bar_4". Each row has **Convert to an input** (it uses the input that already is that message, or makes one, so it gets a tile and a Does list), **Edit lights** (a flash's fixtures) and **Delete**. A row flagged "also flashed by Snare" duplicates a named input's flash: delete it rather than convert it. Claude: `list_raw_mappings`, `edit_raw_mapping`.

### Follow from a fader or pedal (v9)

`follow_x` and `follow_y` move the Follow Move FX's target with a CC or OSC fader: `follow_x` across the stage (0 = the left edge, 127 = the right edge), `follow_y` back (0 = the front edge, 127 = the back). Each keeps the other where it is, e.g. `{input: pedal_2, action: follow_x}`. They need calibrated heads.

`move_size_master` (v22) sets the Autopilot's Move FX master size from a CC or OSC fader, across the rig's `autopilot: move_master: midi_range_m` (default 0 = 1 m, 127 = 6 m), e.g. `{input: pedal_2, action: move_size_master}`. It works under gig lock and glides in.

## MIDI out gear (v21)

Gear is anything the app sends MIDI to: an HX Stomp, a Kemper, a mixer. Each piece of gear has a name, a MIDI out (its alias in Setup, or **0.05 MIDI Out** for the nodes), a channel and a **device profile**, and holds **named messages** such as "02C Blink Bass". Buttons and inputs pick messages by name, so the channel and program numbers live in one place.

```yaml
# outputs.yaml
gear:
  hx:
    name: HX Stomp
    port: HX
    channel: 4
    profile: line6_hx_stomp
    messages:
      blink: {name: 02C Blink Bass, helper: preset, fields: {bank: 2, slot: C}}   # the profile works out PC 5
      snap2: {name: Snapshot 2, parts: [{type: cc, number: 69, value: 1}]}        # or raw parts
```

- **Using a message:** an Override button's `midi:` or an input's Send MIDI part can be `{send: hx.blink}`. Edit the message once and every button that uses it sends the new bytes.
- **Device profiles** turn a form into bytes: for example, the HX Stomp's Preset helper turns bank 2, slot C into PC 5. Built-in profiles cover Generic MIDI, Line 6 HX Stomp, Helix / HX Effects, Kemper, Axe-FX III / FM3 / FM9, Quad Cortex, Boss GT / Katana and Strymon. Only the HX Stomp's numbers have been checked on real gear; the others say **check against your manual**, so test them before a gig. Gear with more than 128 presets sends a bank select (CC0 / CC32) before the program change.
- **Your own profiles** are kept on this laptop and work in every show. A show carries a copy of each one its gear uses, so it still works when opened on another laptop.
- **Rename and delete:** renaming a gear or message updates everything that uses it. A message that's in use can't be deleted; the app lists where it's used.
- **Warnings:** two gear on the same port and channel would each answer the other's messages. Gear on 0.05 MIDI Out on a channel that a MIDI node's input also uses would answer that node's traffic too. A gear whose MIDI out is missing shows one alert.
- **Gig lock:** sending still works; editing doesn't.

### The Outputs section

On the MIDI page, below the inputs, **Outputs** shows one card per gear. Each message is a tile: tap it to send it now. A tile lights when its message goes out and shows how many times it was sent tonight.

- **+ Gear** adds a gear: name, MIDI out, channel, device profile, colour.
- **+ Message** on a card, or ✎ on a tile, opens the message. Choose a helper (for example Preset), fill in the form and check the preview ("02C → PC 5"), or choose **Raw MIDI** and enter the parts yourself. Save.
- **Learn** stores whatever the gear's own controller sends next on the gear's channel (for example, press the FCB1010 switch that changes the HX preset). A bank select followed by a program change is stored as one message.
- **→ Out** on a MIDI Seen list row saves that heard message onto a gear.
- On an Override button or in Send MIDI, choose **Gear message** and pick the gear and the message.
- If you already have buttons with raw MIDI for a gear, **Convert** turns them into gear messages. It only runs when you press it, and a backup is kept.
- **Device profile › Copy to my profiles** opens the profile editor. Change the fields and formulas, press **Check** to see what each helper sends, then **Save**. **Export** saves a profile file to share with another band, and **Import** loads one.

### Claude and gear (v21)

Claude can list, add, rename and delete gear and messages, save device profiles and Override panels, and send a stored message (`send_midi_output`). Under gig lock Claude can still send, but can't edit; Monitor › MIDI out marks its sends "from Claude".

### MIDI node on USB (v21)

A MIDI node or receiver plugged into the laptop for power no longer resets. The app used to open every Espressif USB port to look for DMX nodes, and opening a port that way resets the board. Ports now open without the reset; a board the rig file knows is a MIDI node or receiver isn't opened at all; a port that didn't answer isn't tried again until it's replugged.

## OSC

Turn OSC on in the rig file:

```yaml
osc:
  port: 9000
  allow: [192.168.1.0/24]    # optional; default: this computer and home/venue networks
```

OSC has no password: anything on an allowed network can send to it. On a venue's or a shared Wi-Fi, set `allow` to just the address of your controller (e.g. `allow: [192.168.1.20/32]`), or leave OSC off.

Then make OSC inputs (`type: osc, address: /dmx/grand`) and map them like any other. Faders (grand master, sub-masters, drum flash level) follow the value 0-1. Buttons act when the value is 0.5 or more, or when the message has no value.

## Learn

v15: the MIDI page's separate Learn row and Mapping table are gone; name new messages in **Heard, not named yet** and set what they do in **Does**. **Learn** on an input's row gives that input a new message. The Autopilot page's **Learn** still maps a control to the next pedal or pad you press (it sets what that input does).

The monitor lists every MIDI and OSC message, the input it is ("Kick, vel 98") and what it did. OSC rows show the sender, e.g. `OSC 192.168.1.20`.

## The Seen list (v12)

**MIDI page › Seen** has one row for every different MIDI or OSC message the app has heard: the device, type, channel and number, when it was first and last heard, how many times, its last value, and what it's mapped to (or **unmapped**). A row flashes when its message arrives.

- **Tag** a row to give it a name and, if you like, a role (kick, snare, hat, tom, cymbal, tap tempo, count-in, activity, pedal, button, fader; Darkness only for a CC such as an expression pedal) and map it to an action in one step. It becomes a named input, the same as Learn makes. The role is optional: a pedal, button or fader can be tagged with just a name. If a named input already covers that message (e.g. an FCB1010 pedal from the device file), Tag renames that input instead of adding a second one. A refused Tag (a role the app doesn't know, an unknown action) changes nothing.
- **Clear** (✕) removes a row; **Clear unmapped** and **Clear all** remove many. Clearing never removes a mapping, a group or a tag, and a message comes back when it's heard again.
- **Filter** by device, channel, type, group, or mapped / unmapped / tagged; **sort** by last seen, number or group.

**Groups** colour-code the rows, e.g. Drums blue and FCB1010 amber. **+ New group** gives a group a name, colour and auto-group **rules** (`device=TD-25; channel=10 type=note low=35 high=59`): new messages land in the group whose rule matches most closely (a rule with more conditions wins, so `device=TD-25 low=41 high=50` takes the toms from a plain `device=TD-25` group; a tie goes to the group made first), the rest in Unknown. Tick one or more rows and **Set group** to put them in a group by hand (pick *By the rules* to undo it). A tagged drum pad gets its own sub-group (Kick, Snare…). Each group header folds its rows away (▸ / ▾, remembered on this screen), and a group can be hidden (for noisy controls like a hi-hat pedal), cleared (rows only) or deleted (its rows go back to the rules). The group colour also shows on the Drum page's notes heard and kit rows, in the MIDI monitor and in the MIDI map list. Group edits are refused under gig lock; the list keeps counting.

The list is kept across restarts (up to 500 rows). Groups, rules and tags are saved in the show (`midi_seen.yaml`). Under gig lock the list keeps counting, but tags, groups and Clear are off.
