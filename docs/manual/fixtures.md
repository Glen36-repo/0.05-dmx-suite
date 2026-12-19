# Fixtures and rigs

## Setup wizard

The first time the app opens on a laptop, the setup wizard walks through:

1. **How your lights connect:** it spots a 0.05 node, an Enttec DMX USB Pro or an Enttec Open DMX cable when plugged in; or pick Art-Net, sACN, or no interface yet (simulator).
2. **Which lights you have:** how many of each type; they get free DMX addresses in order.
3. **How MASTER works:** Generic (most rigs) or the 0.05 band rules.
4. **A starter show** made for your lights, playing straight away.
5. **A PIN** for phones (optional).

Every step can be skipped. Run it again any time from the Setup page. It only opens by itself when this laptop hasn't finished it or pressed **Close (don't show again)** (kept in the app's settings, so a new browser tab, browser or phone asks the app, not the browser) and the open show isn't set up yet: a show with lights and outputs that isn't the untouched starter show never gets it uninvited (v26).

## The Fixtures page

**Patch:** every light, its type, DMX universe and start address, groups and the sub-master it follows. This is the one place universes, addresses and groups are changed (v7).

- Type a **Universe** (0-15) and **Address** (1-512); the channels it uses show beside it (e.g. 33-48).
- Addresses that overlap or run past 512 are marked red, and the patch can't be saved until they're fixed.
- **Groups**: tick the groups a light is in, or **+ New group**. A group left with no lights is flagged: if a scene or MIDI map uses it, you're told which and saving is refused until you give it a light or change them; an unused one just goes when you save.
- **Add lights** of a type (several at once); they go on the next free addresses.
- **Auto-patch** gives every light the next free addresses in list order.
- **Find** lights just that one light so you can see which it is.
- ✕ removes a light from the patch, from every rig and (v26) from every MIDI map entry and drum kit pad flash that names it; an entry left with no lights is removed, and the message says which. One Undo puts all of it back. If a look names it directly, you're told which; change the look first. Scenes that name it keep playing without it (a warning).

### Addresses

**Address map and routing** (folded under the patch, opens where you left it) is a 32 x 16 map of each universe's 512 channels: each light's channels shaded and labelled (name, start), free channels blank, overlapping channels red. Every channel shows the value going out now (0-255, brighter = higher), taken from what the chosen interface really sent (**Values from**). If the interface hasn't sent anything, the map says so and shows no values: that's the first check when the software runs but the rig is dark. **Print** prints it for load-in.

**Outputs** under it is the routing table: universe, interface, state, fps, frames, errors and last frame, for USB interfaces and wireless nodes alike, with problems underneath (a universe with lights but no output, an output for a universe with no lights, an output with no universe given).

**Fixture types:** the channel list of each kind of light. Set each channel's role, its default value, which pixel it belongs to (bars) and whether it runs backwards (invert).

- **Test on** picks a patched light of that type and gives every channel a slider; double-click a slider to let go.
- **Colour mixing auto** makes colours from what the light has: white (and amber) are mixed in from the colour, a white-only or dimmer-only light follows the colour's brightness, and a colour-wheel light goes to the nearest wheel slot. Types from before this version are set to **off** (colours sent as written) so your shows look the same.
- **Colour wheel slots** and **gobo slots** give names to wheel positions, so scenes can say `colour_wheel: red` or `gobo: dots`.
- **Import from Open Fixture Library…** reads a fixture file from [open-fixture-library.org](https://open-fixture-library.org); colour and gobo wheels and pixel layouts come across. Check it against the manual, tick **Checked on the real light**, then save.
- **Export (OFL)** saves a type as an Open Fixture Library file to share.

Channel roles: dimmer, red, green, blue, white, amber, uv, pan, tilt, pt_speed, colour_wheel, gobo, strobe, zoom, focus, frost, prism, haze, haze_fan (a 2-ch haze machine's fan, from 19/12/2026), fixed. A `_fine` channel after dimmer, pan, tilt, zoom or focus makes it 16-bit.

From the command line:

```bash
dmx-suite import-ofl fixture.json --mode 11-channel --key mhl36
dmx-suite export-ofl mhl36 -o mhl36.json
```

## Rigs

A rig (`rigs/`) says which lights are there tonight and how they're run, so several set-ups (full rig, small pub, acoustic) sit side by side. The **Rig settings** tab (v15):

- **Rig tiles** along the top: each rig's name, how many lights, its output and rule profile. The running one says **RUNNING**; the others have **Run this rig** (switches without stopping) and **Edit**. **+ New rig** starts a blank rig or a copy of the one you're editing.
- **Editing: <rig>** is always shown, so you know when the rig you're changing isn't the one running, with **Duplicate**, **Rename**, **Delete** (not the running rig) and **Save rig**.
- **Lights in this rig**: chips by kind (Heads, Bars, Washes, Other); tap one to leave it at home; **All** / **None**.
- Cards: **General** (rule profile, grand master at start, master fade, scene / show fade), **Levels** (heads, bars, washes, kick, drum flash), **Haze** (which light is the **haze machine**, shown with its universe and channel: the same setting as Perform › Haze › Machine; the address itself is set in Patch), **DMX outputs** (a row per output with its state on the running rig), **Inputs** and **Tempo**.
- Moving-head limits are on the [Heads](heads.md#head-limits-v8) page; intensity curves are on Fixture types.

Changes apply straight away, except outputs, MIDI inputs and OSC, which apply after a restart. Shows adapt to the rig: effects for missing lights are skipped or moved.

## Intensity curves (v10)

A fixture type (v15) shows three cards above its Channels table: **Type** (name, kind, sub-master, colour mixing, colour only, checked on the real light), **Movement and layout** (pan / tilt range, layout shape and size, the 3D size in metres and beam angle) and **Intensity curve**: the output curve (what's sent) with its graph, the light curve (what the fixture does), minimum on, resolution (8- or 16-bit, from the channels), the fixture's own curve setting, **Match**, **Fade test** and the 8-bit-with-a-curve warning. The curve belongs to the type, so it's the same in every rig. See [Intensity curves and the simulator](intensity.md).

## Rule profiles

Each rig picks how the rules work with `profile:`:

| Profile | MASTER | Scenes | Drum flash |
| --- | --- | --- | --- |
| `generic` | No on/off role | Set colour and `intensity` (0-1) | Off |
| `0.05_band` | Owns on/off; scenes are colour only | Colour only | v11: with **DRUM** on (and MASTER on) |

Change single settings with a block:

```yaml
profile:
  base: 0.05_band
  master_exempt: [kick]   # lights MASTER never affects
```

The safety rules apply under every profile (see [Safety and troubleshooting](troubleshooting.md)).

## Haze settings

v12.1: haze settings, presets and controls moved to **Perform › Haze**: see [Haze](haze.md).
