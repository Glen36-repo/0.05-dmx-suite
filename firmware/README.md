# Node firmware

| Env | Board | Job |
| --- | --- | --- |
| `node` | M5Stack CoreS3 SE + Unit DMX | USB serial from the laptop → wired DMX + ESP-NOW to receivers; relays heartbeats; fallback looks; status screen |
| `receiver` | M5Stack AtomS3 Lite + Unit DMX | ESP-NOW → wired DMX; heartbeat every second; LED status; follows the node's radio channel |
| `node_atom` | M5Stack AtomS3 Lite + Unit DMX | The node's job on an AtomS3 Lite: same protocol, radio, fallback looks and wired DMX. A status LED and the button stand in for the screen and touch |
| `midi` | M5Stack AtomS3 Lite + Unit MIDI (U187) | DIN MIDI in to the radio: on to the laptop through the node, and out of every other MIDI node's DIN OUT; heartbeat; LED status |

Firmware 0.2 (v2 R8; 0.2.1 fixes the false fallback / false silence found on the first bench test) speaks protocol v1.1:
- radio sequence numbers per universe;
- fallback looks for up to 4 universes, with fallback, blackout and keep-alive on every universe;
- radio channel set from the laptop;
- request ids;
- status flags;
- the CoreS3 screen (M5Unified).

The app works with 0.1 too, and says to update it.

Protocol: `../docs/PROTOCOL.md`. Shared code: `include/proto.h` (also compiled on the host by `tests/test_firmware_proto.py`).

## Before the first flash

1. Unit DMX pins are in `include/config.h` (`DMX_TX_PIN`, `DMX_RX_PIN`). AtomS3 Lite Grove G2 TX / G1 RX is confirmed on the bench; CoreS3 SE PORT.C G17 TX / G18 RX is not yet. There is no direction pin. The Unit DMX's **120 Ω switch** matters and the rule is not settled: on the bench one unit lit a bar with it off, another only with it on. If a light shows no DMX or stays dark, flip it.
2. Pick the band pairing key. Every board must use the same one.

## Build and flash

Run these from this folder.

```bash
PLATFORMIO_BUILD_FLAGS='-DPAIRING_KEY=\"your-band-key\"' pio run -e node -t upload
```

```bash
PLATFORMIO_BUILD_FLAGS='-DPAIRING_KEY=\"your-band-key\"' pio run -e receiver -t upload
```

```bash
PLATFORMIO_BUILD_FLAGS='-DPAIRING_KEY=\"your-band-key\"' pio run -e node_atom -t upload
```

On Windows PowerShell, set the variable first:

```powershell
$env:PLATFORMIO_BUILD_FLAGS='-DPAIRING_KEY=\"your-band-key\"'
```

## Receiver LED

| Colour | Meaning |
| --- | --- |
| Yellow | Booting |
| Red | No data from the node (black output after 5 s; every light full, haze off, after 60 s) |
| Blue | Receiving, not named yet |
| Green | Receiving, named |
| White flashing | Identify |
| Purple blinking | Lost the node: looking for it on every radio channel |

## AtomS3 Lite as the node (`node_atom`)

Any AtomS3 Lite + Unit DMX can be the node: flash it with `node_atom`. Use it to test before the CoreS3 arrives, or as a spare if the CoreS3 fails. Flash `receiver` to turn it back. The app treats it as the node and shows "AtomS3 Lite" on the output badge. Its name, universe, radio channel and fallback looks are stored on the board, like the CoreS3's.

| LED | Meaning |
| --- | --- |
| Yellow | Booting |
| Green | LIVE: frames arriving from the laptop |
| Amber | FALLBACK: laptop quiet, fallback looks running |
| Red | BLACKOUT |
| Red, fast blink | DMX OUTPUT FAILED (check the Unit DMX wiring) |
| White flashing | Identify (from the laptop, or press the button: 3 s) |
| Cyan blip every 2 s | DEV PAIRING KEY (built without the band key) |

Unit DMX on the Grove port: G2 TX / G1 RX, as the receiver.

## MIDI node (`midi`, firmware 0.3; MIDI out from 0.4)

An AtomS3 Lite + Unit MIDI (U187) on the Grove port. Whatever arrives on the unit's DIN IN is sent over the radio:
- the node passes it to the laptop over USB, where it shows up as a MIDI input port called `0.05 MIDI <name>` (the end of its MAC until it is named), for the monitor, MIDI learn, named inputs and the drum kit;
- every other MIDI node plays it out of its DIN OUT, so a pedal board can drive another MIDI device with no laptop in between (`-DMIDI_OUT=0` turns that off).

```powershell
$env:PLATFORMIO_BUILD_FLAGS='-DPAIRING_KEY=\"your-band-key\"'
pio run -e midi -t upload
```

The node (CoreS3 or `node_atom`) needs firmware 0.3 too, and the app a build that reads MIDI from the node.

| LED | Meaning |
| --- | --- |
| Yellow | Booting |
| Green | Linked to the rig, named |
| Blue | Linked, not named yet |
| Red | Nothing heard from the rig |
| Cyan flash | MIDI in or out |
| White flashing | Identify |
| Purple blinking | Looking for the rig on every radio channel |

- **Button:** sends a test note (channel 16, note 127: on when pressed, off when released). Use it to check the link with no MIDI gear plugged in.
- **USB serial (115200):** one line per message (`in  9F 7F 64`, `out ...`), for the bench.
- **Pins:** G1 receive (DIN IN), G2 transmit (DIN OUT and the unit's synth chip), from M5Stack's pin map. Confirmed on the bench 04/12/2026 (switch SEPARATE for DIN OUT).
- **BYPASS / SEPARATE switch on the unit:** it decides whether DIN IN reaches the Atom and whether the Atom reaches DIN OUT. M5Stack's pages disagree on which position does which. If the LED doesn't flash cyan when MIDI goes in, or nothing comes out of DIN OUT, move the switch.
- Each message goes over the air 3 times; the repeats are dropped at the other end. Running status is expanded. SysEx, active sensing and MIDI clock are not sent (`-DMIDI_SEND_CLOCK=1` sends clock).
- Name it like a receiver (`dmx-node-test assign`, or the Setup page). It has no universe.

### MIDI out from the laptop (firmware 0.4)

The app's MIDI output **0.05 MIDI Out** goes laptop → USB → node → radio → every MIDI node whose **DIN OUT source** includes the laptop → its DIN OUT. Set the source per MIDI node on **Setup › Nodes** (DIN OUT: Laptop + MIDI nodes (default), Laptop, Other MIDI nodes, Off). Different gear is kept apart by MIDI channel. Flash **the node and every MIDI node** with 0.4 together (a 0.3 node drops a 0.4 MIDI node's heartbeats).

**Thru guard (0.4.3):** gear with MIDI THRU on (HX Stomp, Kemper, Axe-FX, most pedalboards) wired IN and OUT to one MIDI node sends back everything the node plays out of DIN OUT. The node drops a DIN IN message that matches one it played within 250 ms (one per message played, so a real second press still goes through) and logs `echo` on its USB serial line. `-DMIDI_THRU_GUARD=0` turns it off; `-DMIDI_THRU_GUARD_MS=` sets the window. A DIN OUT → DIN IN cable on one node (the bench check below) is now eaten by the node too: build with the guard off for that check.

Bench, before the gig (Glen):
1. **OUT pin and switch:** with the MIDI node on a MIDI monitor (or the HX Stomp), press **Send test** on Setup › Devices › 0.05 MIDI Out. Nothing out: try the BYPASS / SEPARATE switch the other way, then G1 / G2 swapped (`-DMIDI_TX_PIN=1 -DMIDI_RX_PIN=2`). Record what worked here: pin G2 TX / G1 RX (the defaults), switch SEPARATE — confirmed 04/12/2026 by a DIN OUT → DIN IN loop on the Midi Rack node (the app logged the echo as "loop guard"). The swapped pins gave nothing. The SAM2695 headphone check stayed silent even on the working pins, so don't use it as a test.
2. **HX Stomp MIDI IN:** Glen's unit has a 5-pin DIN MIDI IN (04/12/2026): a standard MIDI cable, no adapter.
3. **HX Stomp receive channel:** set it in the HX's Global Settings › MIDI so it only answers its own channel; use that channel in the app. Channel: 4 (PC 5 = 02C, PC 6 = 03A).
4. **Latency:** cable one MIDI node's DIN OUT to another MIDI node's DIN IN (set the second to Off so it doesn't loop). Send test shows the out line and, a moment later, the in line on Monitor › MIDI; half the gap is the one-way time. Target under 10 ms typical. Do 50 in a row and check none is missing. Result: ____ ms, ____ / 50.

## Flashing the CoreS3 SE a second time

Once the node firmware has run on a CoreS3 SE, `pio run -t upload` fails with "No serial data received" (esptool's loader stub loses the USB link; seen 01/12/2026, cause not found). Build, then write the app with the ROM loader:

```powershell
pio run -e node
python "$env:USERPROFILE\.platformio\packages\tool-esptoolpy\esptool.py" --chip esp32s3 --port COMx --no-stub write_flash 0x10000 .pio\build\node\firmware.bin
```

## Node screen (CoreS3)

The screen shows the node's name, the mode in large letters (LIVE green, FALLBACK amber, BLACKOUT red), its universe and frame rate, receivers online, radio channel and firmware version. Warnings appear in red or yellow: DMX OUTPUT FAILED (check the Unit DMX wiring) and DEV PAIRING KEY (built without the band key). From firmware 0.4.2, "USB skipped N" beside the mode counts messages to the laptop the node had to drop because the laptop wasn't reading (DMX out is never held up for them); a number that keeps rising means the app has stalled or the USB link is poor. Identify from the laptop flashes the screen. The screen only redraws the lines that changed, so it doesn't hold up DMX.

From firmware 0.3 the screen also lists every board it has heard, one line each: `D` for a DMX receiver or `M` for a MIDI node, its name (or the end of its MAC until it is named), signal strength in dBm, then loss % for a receiver or the count of MIDI packets passed on for a MIDI node. Green is online, yellow is weak (below -80 dBm, or more than 10 % loss), red is offline. The line above the list counts them: `DMX 4/5   MIDI 2/2` is online / heard. With more boards than fit, tap the screen for the next page. A tap no longer flashes the screen white.

## Radio channel

The node and receivers start on channel 1 (`RADIO_CHANNEL` at build time). To move them, for example away from a venue's Wi-Fi, use **Move radio** on the Setup page, or put `radio_channel: 6` in the rig file: the app sets it whenever the node connects.

The node tells its receivers, then moves. A receiver that was off at the time finds the node again by itself within about 15 s: after 10 s of silence it tries each channel in turn and remembers the one it finds.

## First test

1. Flash the node, plug it into the laptop, and run `dmx-node-test ports` to find its COM port.
2. Run `dmx-node-test --port COMx check`. The node should answer pings and show as `new`.
3. Power the receivers. They appear as `new` with signal strength and loss.
4. Name each one with `assign`, then run `chase` and watch the rig.
5. Unplug USB. After 2 s the node should run the fallback look. The app stores one for each universe whenever the node connects (Setup page: **Send fallback looks again**); `dmx-node-test fallback` sets a test one.

## Bench test (can't be done in the cloud build)

These need the real boards. Tick them off before the first gig on firmware 0.2:

1. **Pins:** Unit DMX on CoreS3 SE PORT.C (G17/G18) and AtomS3 Lite Grove (G2/G1). Is there a direction (DE/RE) pin? If so, set `DMX_EN_PIN`.
2. **Port C power:** with `M5.begin` powering the Grove ports, does the Unit DMX get 5 V and stay up through a show? Does M5Unified leave G17/G18 free for the DMX UART?
3. **Flash both envs** with the band key; the screen must not say DEV PAIRING KEY.
4. **Screen:** LIVE / FALLBACK / BLACKOUT and the counts match the app's Setup page; identify and tap flash it; no visible DMX stutter while it redraws.
5. **Two universes:** a receiver on universe 1 and one on 0. Loss should read about 0 % on both (firmware 0.1 showed about 50 %).
6. **Fallback on every universe:** unplug USB; both receivers show their universe's static look within 2 s. Blackout reaches both.
7. **Channel move:** Move radio to 6 with every receiver on; then switch one receiver off, move to 11, and switch it back on. It should blink purple, then go green on 11 within about 15 s.
8. **AtomS3 Lite node (`node_atom`):** `dmx-node-test check` answers and says `board=AtomS3 Lite`; the LED follows LIVE / FALLBACK / BLACKOUT; the button flashes it white for 3 s; the frame rate holds at the show rate (40 fps, 512 channels) over the Atom's USB with no stutter on the rig.
9. **Spare swap:** switch a receiver off, switch a spare on, and use Replace with spare. The spare takes the name and universe; the rig file has the new MAC.
10. **Naming:** name a receiver; the app says it was confirmed. Name one that's out of range; the app says it wasn't.
11. **Lost look (0.5):** with the app open and a light and the haze machine on receivers, wait 15 s, then unplug the node. Dark after 5 s; at 60 s every light full white, no haze, no strobing. Plug the node back in: the show returns. Power a receiver up with the node off: it stays dark.

### MIDI node drops after about 15 s on its own power (v21 check)

The app isn't the cause: it marks a board offline 5.5 s after its last 1 s heartbeat (late, amber, at 3.5 s). Two firmware / power causes
fit "about 15 s":

- **The MIDI node starts scanning.** It counts itself linked only while it hears radio packets from the rig (the
  node's DMX chunks, about every 100 ms while the laptop sends a universe). After 10 s with nothing heard
  (`SCAN_AFTER_MS`) it hops channels every 300 ms looking for the node. While it hops, its heartbeats go out on the
  wrong channel, so the app drops it at 10 s + 5.5 s.
- **A USB power bank switches off.** Many banks cut power after 10 to 30 s when the draw is low. An AtomS3 Lite +
  Unit MIDI can be under that threshold.

Checks, in order:

1. Plug the MIDI node into a wall USB charger (not a power bank). If it now stays up, it's the bank: use a bank with
   an "always on" or low-current mode.
2. Keep the app sending (DMX node screen shows LIVE and a frame count rising). Watch the MIDI node LED. Does it go
   from linked to the purple scan blink at about 10 s? If so, the node isn't sending radio packets it can hear. Check
   both are on the same channel and band key, and that the rig sends a universe through the node.
3. With the node on USB (the app's Setup page shows its frame count), unplug the MIDI node's USB, power it from a
   charger, and note the seconds until the app shows it offline. 13 to 15 s points to scanning; 3 to 4 s means its
   heartbeats never got through at all.
4. Note which one it was here, so the fix (a node keepalive to MIDI nodes, or a power note in the manual) goes in
   the next firmware.
