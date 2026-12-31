# 0.05 node link protocol (v1.3)

USB serial between the laptop and the CoreS3 SE node, and ESP-NOW between the node and the AtomS3 Lite receivers. Python side: `dmx_suite/node/protocol.py`. Firmware side: `firmware/include/proto.h`. Both must match this file; `tests/test_firmware_proto.py` checks the two encoders produce identical bytes.

v1.1 (firmware 0.2, v2 R8) only adds to v1, so either side can be older:
- two new requests (SET_FALLBACK_U, SET_CHANNEL);
- an optional request id byte at the end of every request that gets an ACK, echoed as a third ACK byte;
- two bytes at the end of STATUS.

The laptop sends request ids and the new requests only to firmware 0.2 or later (it reads the version from the node's heartbeat), and reads both STATUS sizes.

All multi-byte integers are little-endian.

## 1. USB serial framing

The node is a USB CDC device; baud rate is ignored.

```
+------+------+---------+-----------------+---------+
| 0xA5 | type | len u16 | payload[len]    | crc u16 |
+------+------+---------+-----------------+---------+
```

- Start byte `0xA5`.
- `len` is the payload length, 0–1100 bytes. Anything larger is a framing error.
- `crc` is CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection, no final XOR) over `type`, `len` and `payload`.
- Unknown `type` values are rejected as soon as the header arrives, so a stray `0xA5` in the data can't stall the parser waiting for a bogus length. New message types must be added to both parsers.
- Resync: on an unknown type, bad length or CRC the receiver drops the start byte and scans for the next `0xA5`. Counted in `crc_errors`.

### Laptop → node

| Type | Name | Payload | Reply |
| --- | --- | --- | --- |
| `0x01` | DMX_FRAME | `universe u8`, `channels[1..512]` (missing channels = 0) | none |
| `0x02` | BLACKOUT | `universe u8` (`0xFF` = all) | none |
| `0x03` | PING | `token u32` | PONG |
| `0x04` | SET_FALLBACK | see §3 | ACK |
| `0x05` | ASSIGN | `mac[6]`, `universe u8`, `name[16]` (UTF-8, NUL-padded) | ACK |
| `0x06` | IDENTIFY | `mac[6]`, `seconds u8` | ACK |
| `0x07` | STATUS_REQ | none | STATUS |
| `0x08` | SET_FALLBACK_U | `universe u8`, then a fallback look (§3) | ACK (v1.1) |
| `0x09` | SET_CHANNEL | `channel u8` (1–13) | ACK (v1.1) |
| `0x0A` | MIDI_SEND | 1 to 32 bytes of whole MIDI messages, status byte included (no running status) | none; ACK `BAD_LENGTH` only if the length is wrong (v1.2, firmware 0.4) |
| `0x0B` | SET_LOST_U | `universe u8`, `channels[512]`: the lost look (§4) for that universe's receivers | ACK (v1.3, firmware 0.5) |

v1.1 request ids: SET_FALLBACK, SET_FALLBACK_U, SET_LOST_U, SET_CHANNEL, ASSIGN and IDENTIFY may carry one extra byte at the end, `req u8`. The ACK then carries it as a third byte, so the laptop can tell which request an ACK answers (one that timed out can't be mistaken for the next).

- DMX_FRAME is output on the next DMX packet. The node does not wait for its own tick, so a drum hit reaches the wire within one DMX packet time (~23 ms worst case for 512 channels, less for shorter frames).
- BLACKOUT holds all channels at 0 until the next DMX_FRAME. It is the panic button, so it does not time out into the fallback look.
- ASSIGN / IDENTIFY with the node's own MAC act on the node; any other MAC is forwarded to that receiver over ESP-NOW. The receiver's next heartbeat carries the new name/universe, which is the laptop's confirmation: the app waits up to 4 s for it and says whether it took.
- The node keeps every universe it is sent (up to 16): its last frame, which it resends to that universe's receivers as a keep-alive every 100 ms, and its own radio sequence number. A universe is dropped 10 s after its last frame unless it has a fallback look.
- BLACKOUT with `0xFF` blacks out every universe the node is keeping, over the radio too, and the keep-alive goes on sending black.
- MIDI_SEND (v1.2): the node broadcasts it as MIDI_TO (§4, target all). Every MIDI node whose DIN OUT source includes the laptop plays it; nobody acknowledges it. An older node answers ACK `UNKNOWN_TYPE`.
- SET_CHANNEL: the node stores the channel, tells its receivers (SET_CHANNEL radio packet, every 50 ms for 400 ms) and then moves. A receiver that hears nothing from the rig for 10 s listens on each channel in turn (300 ms each) until it finds the node again, and stores that channel.

### Node → laptop

| Type | Name | Payload |
| --- | --- | --- |
| `0x81` | STATUS | see below, sent every 1 s and on STATUS_REQ |
| `0x82` | HEARTBEAT | heartbeat record (§2), node's own every 1 s, receivers' relayed as received |
| `0x83` | ANNOUNCE | heartbeat record, sent on node power-up and the first time a receiver is heard |
| `0x84` | PONG | `token u32` (echo) |
| `0x85` | ACK | `acked_type u8`, `code u8`, and `req u8` if the request carried one (v1.1) |
| `0x86` | LOG | UTF-8 text |
| `0x87` | MIDI | `mac[6]` of the MIDI node, then 1 to 32 bytes of whole MIDI messages, status byte included (firmware 0.3). An older app ignores it |

STATUS payload (20 bytes; firmware 0.1 sends only the first 18):

| Field | Type | Notes |
| --- | --- | --- |
| uptime_ms | u32 | |
| frames_rx | u32 | DMX_FRAME messages received |
| frame_rate_x10 | u16 | DMX_FRAME/s × 10, over the last second |
| crc_errors | u32 | framing + CRC errors |
| other_errors | u16 | NAKs, wireless send failures |
| mode | u8 | 0 = live, 1 = fallback, 2 = blackout |
| receivers_online | u8 | receivers heard in the last 5.5 s (3.5 s before firmware 0.4.2) |
| flags | u8 | v1.1: bit 0 = built with the development pairing key, bit 1 = wired DMX driver didn't start, bit 2 = AtomS3 Lite standing in as the node (`node_atom` build: status LED, no screen) |
| channel | u8 | v1.1: radio channel in use |

ACK codes: 0 ok, 1 bad length, 2 bad value, 3 unknown target, 4 storage error, 5 unknown type.

## 2. Heartbeat record (37 bytes; 42 from a 0.4 MIDI node)

Used by HEARTBEAT, ANNOUNCE and the ESP-NOW receiver heartbeat.

| Field | Type | Notes |
| --- | --- | --- |
| mac | u8[6] | chip MAC, the node's unique ID |
| node_type | u8 | 1 = DMX TX (the node: CoreS3, or an AtomS3 Lite on the `node_atom` build), 2 = DMX RX (AtomS3), 3 = MIDI |
| fw | u8[3] | major, minor, patch |
| uptime_s | u32 | |
| rssi | i8 | dBm; `127` = not applicable (wired node) |
| loss_pct | u8 | 0–100; `255` = not applicable |
| last_data_age_ms | u32 | age of last DMX frame / MIDI message; `0xFFFFFFFF` = never |
| universe | u8 | `0xFF` = unassigned |
| name | u8[16] | UTF-8, NUL-padded; empty = new, unnamed node |

Laptop health states (`dmx_suite/node/health.py`):

- **online**: heartbeat within 3.5 s, signal OK
- **weak**: online but RSSI < −80 dBm or packet loss > 10 %
- **late** (v23): 3 missed heartbeats (none for 3.5 s); amber, still counted as connected, no alert
- **offline**: 5 missed heartbeats (none for 5.5 s; 3 before v23), or expected by the rig config and never seen
- **new**: heard, but name is empty (needs naming and assigning)

## 3. Fallback look

When no DMX_FRAME has arrived for `hold_ms`, the node switches from live to fallback mode and renders the stored looks until frames return. The same applies at power-up, so a node that boots without the laptop goes straight to the safe default. Stored in NVS, so they survive power cycles.

- SET_FALLBACK stores the look for the node's own universe.
- SET_FALLBACK_U (v1.1) stores one for any universe, up to 4 universes.
- In fallback every universe the node keeps gets its own look, or black if it has none. Without a stored look that is the node's own universe; with one, it includes the radio universes.

The laptop sends the looks when the node connects or restarts: each universe's static look with MASTER on and haze at 0.

SET_FALLBACK payload:

| Field | Type | Notes |
| --- | --- | --- |
| hold_ms | u16 | time without frames before fallback starts (default 2000) |
| period_s | u16 | time for one full colour-wheel cycle (0 = static first colour) |
| level | u8 | RGB brightness 0–255 |
| n_rgb | u8 | number of RGB start addresses, 0–32 |
| rgb_addr | u16[n_rgb] | 1-based DMX address of each red channel (green/blue follow) |
| base | u8[512] | static channel values, e.g. dimmers up and everything else 0 |

Render: start from `base`, then every RGB triple is set to the current colour-wheel hue × `level`. All triples share the same hue (slow whole-rig fade). The laptop is responsible for keeping haze and pan/tilt-sensitive channels sensible in `base`; the node does not know fixture types.

## 4. ESP-NOW (node ↔ receivers)

All packets start with an 8-byte header:

| Field | Type | Notes |
| --- | --- | --- |
| magic | u8[2] | `'O' '5'` |
| version | u8 | 1 |
| kind | u8 | packet kind |
| net_id | u32 | FNV-1a 32 of the band pairing key |

Packets with the wrong magic, version or net_id are ignored. This keeps other bands' or venues' gear off the rig; it is a pairing filter, not encryption.

| Kind | Direction | Body |
| --- | --- | --- |
| `0x01` DMX_CHUNK | node → broadcast | `universe u8`, `seq u8`, `offset u16`, `len u8`, `data[len]` (≤ 200) |
| `0x02` ASSIGN | node → broadcast | `mac[6]`, `universe u8`, `name[16]` |
| `0x03` IDENTIFY | node → broadcast | `mac[6]`, `seconds u8` |
| `0x04` SET_CHANNEL | node → broadcast | `channel u8` (v1.1) |
| `0x05` LOST_CHUNK | node → broadcast | as DMX_CHUNK; `seq` is the version of the lost look (v1.3) |
| `0x10` HEARTBEAT | receiver → broadcast | heartbeat record (§2) |

MIDI nodes (firmware 0.3: AtomS3 Lite + Unit MIDI, env `midi`) add one kind, sent by the MIDI node as a broadcast:

| Kind | Body |
| --- | --- |
| `0x11` MIDI_MSG | `seq u8`, `len u8`, `data[len]` (1 to 32 bytes of whole MIDI messages) |

- Every MIDI_MSG goes out 3 times with the same `seq`, because broadcasts are not acknowledged. Listeners keep the last `seq` per sender and drop the repeats.
- The node passes each one to the laptop as MIDI (`0x87`). Every other MIDI node writes it to its DIN OUT, so a pedal board reaches another MIDI device with no laptop in between.
- Running status is expanded before sending. SysEx, system common, active sensing and (unless built with `MIDI_SEND_CLOCK=1`) clock are not sent.
- A MIDI node sends the heartbeat record with `node_type` 3 and `last_data_age_ms` = time since its last MIDI message. It takes ASSIGN (name; from firmware 0.4 the universe byte is its DIN OUT source, below), IDENTIFY and SET_CHANNEL, and looks for the rig on every channel like a receiver.

v1.2 (firmware 0.4) adds MIDI out from the laptop:

| Kind | Body after the header |
| --- | --- |
| `0x12` MIDI_TO | `seq u8`, `target[6]` (`FF:FF:FF:FF:FF:FF` = every MIDI node; the app always sends that), `len u8`, `data[len]` (1 to 32 bytes of whole MIDI messages) |

- The node sends it (from USB MIDI_SEND) 3 times with one `seq`; MIDI nodes drop the repeats as for MIDI_MSG.
- **DIN OUT source**, per MIDI node, stored in its flash: `0` Off, `1` Laptop (plays MIDI_TO), `2` Other MIDI nodes (plays MIDI_MSG: firmware 0.3's behaviour), `3` Both (default). Set with ASSIGN's universe byte (`0xFF` leaves it as it is). A 0.3 MIDI node ignores MIDI_TO (unknown kind), so mixed firmware is safe; it just doesn't play laptop MIDI.
- A MIDI node never sends MIDI_TO back over the radio or up as MIDI in: no loops through the radio alone.
- **Thru guard (firmware 0.4.3)**: gear with MIDI THRU wired IN + OUT to one MIDI node closes a loop (DIN OUT -> gear -> DIN IN). The MIDI node keeps the last 16 messages it played out of DIN OUT (MIDI_MSG or MIDI_TO) with the time; a message on DIN IN that matches one within 250 ms (same status / channel / data; note-on velocity 0 = note-off, note-off velocity ignored) is dropped: not radioed, logged `echo` on USB serial. The match is used up, so a second real press of the same note inside the window is sent. Build flags `MIDI_THRU_GUARD` (1) and `MIDI_THRU_GUARD_MS` (250). No wire change. The app also drops a message that arrives on a second `0.05 MIDI <node>` port within 50 ms of the first (older firmware).
- Its DIN OUT ring (256 bytes) is shared by MIDI_MSG and MIDI_TO; a packet goes in whole or is dropped and counted, so messages never interleave.
- Its heartbeat gains a 5-byte tail: `din_out u8`, `midi_out_sent u16`, `midi_out_dropped u16` (packets, wrapping). The node passes the 42-byte record up as is; a 0.3 node drops 42-byte heartbeats, so the node and the MIDI nodes go to 0.4 together.

- A 512-channel frame goes as 3 chunks (offsets 0, 171, 342) with the same `seq`. Receivers write each chunk straight into their output buffer, so there is no reassembly delay.
- `seq` counts per universe (v1.1). With one shared counter (firmware 0.1), a receiver saw every packet for another universe as a gap and reported about 50 % loss on a two-universe rig.
- Loss is worked out on the receiver from gaps in `seq` on its own universe, over the last second.
- RSSI is measured on the receiver from the node's packets.
- Receivers output the universe they are assigned; an unassigned receiver follows universe 0, so a fresh single-universe rig works before anything is named.
- A receiver that hears nothing for 5 s outputs black (the node already runs the fallback look while the laptop is away, so silence means the node itself is gone).
- **Lost look (v1.3, firmware 0.5)**: a receiver that hears no DMX_CHUNK or LOST_CHUNK from the node, on any universe, for 60 s outputs its universe's lost look until the node's next whole frame. The app works the look out from the patch (every light full on every colour, haze 0, strobe and mode channels at their defaults, heads where the static look points them within their limits) and sends it when the node connects and when the rig changes. The node (up to 4 universes, RAM only) broadcasts it one chunk every 500 ms, over and over. A receiver takes it once all three chunks of one `seq` are in, keeps it in RAM, and drops it when it's moved to another universe, so one powered up with no node about stays black. Older receivers ignore LOST_CHUNK.

## 5. Pairing key

Every board in the rig must be built with the same key:

```bash
PLATFORMIO_BUILD_FLAGS='-DPAIRING_KEY=\"your-band-key\"' pio run
```

Without it, the firmware uses a development key and will only pair with other development builds; the build prints a warning, the node's screen says DEV PAIRING KEY, and the app's status bar warns too (STATUS flag). The laptop does not need the key.
