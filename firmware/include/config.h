// Build-time settings for the node and receiver firmware.
#pragma once

#define FW_MAJOR 0
#define FW_MINOR 5
#define FW_PATCH 0

// Band pairing key: every board in the rig must be built with the same one.
//   PLATFORMIO_BUILD_FLAGS='-DPAIRING_KEY=\"your-band-key\"' pio run
#ifndef PAIRING_KEY
#define PAIRING_KEY "0.05-dev-key-change-me"
#define PAIRING_KEY_DEV 1
#warning "Built with the development pairing key: any other development build can join this rig. Set PAIRING_KEY for the gig (see firmware/README.md)."
#else
#define PAIRING_KEY_DEV 0
#endif

// ESP-NOW Wi-Fi channel at first boot; node and receivers must match. Changed later from the
// laptop (SET_CHANNEL); the node tells its receivers, and a receiver that loses the node looks
// for it on every channel.
#ifndef RADIO_CHANNEL
#define RADIO_CHANNEL 1
#endif

// Unit DMX (U183) on the Grove port.
// CoreS3 SE PORT.C: G17 = TX, G18 = RX. AtomS3 Lite Grove: G2 = TX, G1 = RX
// (receiver, and the node_atom build: an AtomS3 Lite standing in as the node).
// AtomS3 Lite pins confirmed on the bench 30/11/2026 (the unit drives G1; DMX out on G2 lights a bar).
// The unit switches direction by itself: no enable pin. CoreS3 PORT.C pins not yet confirmed.
#if defined(NODE_BUILD) && !defined(NODE_ATOM)
#ifndef DMX_TX_PIN
#define DMX_TX_PIN 17
#endif
#ifndef DMX_RX_PIN
#define DMX_RX_PIN 18
#endif
#else
#ifndef DMX_TX_PIN
#define DMX_TX_PIN 2
#endif
#ifndef DMX_RX_PIN
#define DMX_RX_PIN 1
#endif
#endif
#ifndef DMX_EN_PIN
#define DMX_EN_PIN -1
#endif

// DMX break: one 0x00 sent at this baud = 9 bits of break, then 2 stop bits of mark after break.
// 40000 -> 225 us break / 50 us MAB (0.4.1). 80000 (0.4.0) -> 112 / 25 us: too short for an LCB803
// bar and BeamZ SlimPar 35s (05/12/2026). Lower = longer: 30000 -> 300 / 67 us.
#ifndef DMX_BREAK_BAUD
#define DMX_BREAK_BAUD 40000
#endif

// Unit MIDI (U187) on the AtomS3 Lite Grove port (env midi). M5Stack's pin map: yellow = the unit's
// receive, white = the unit's transmit, so G1 hears the DIN IN socket and G2 feeds DIN OUT (and the
// unit's synth chip). Not yet confirmed on the bench. The unit's BYPASS / SEPARATE switch decides
// whether DIN IN reaches G1 and whether G2 reaches DIN OUT; M5Stack's own pages disagree on which
// way round, so try both positions (see firmware/README.md).
#ifndef MIDI_RX_PIN
#define MIDI_RX_PIN 1
#endif
#ifndef MIDI_TX_PIN
#define MIDI_TX_PIN 2
#endif
// 1 = this MIDI node may play MIDI out of its DIN OUT (from the other MIDI nodes and / or the laptop, by its
// DIN OUT source, set from the app); 0 = never (a build with DIN OUT wired to nothing)
#ifndef MIDI_OUT
#define MIDI_OUT 1
#endif
// 1 = drop a DIN IN message that matches one this node played out of DIN OUT within MIDI_THRU_GUARD_MS
// (0.4.3, #72): gear with MIDI THRU wired IN + OUT to this node would otherwise send every note back.
#ifndef MIDI_THRU_GUARD
#define MIDI_THRU_GUARD 1
#endif
#ifndef MIDI_THRU_GUARD_MS
#define MIDI_THRU_GUARD_MS 250
#endif
// 1 = pass MIDI clock (F8) on. Off: a drum module's clock is 24 messages a beat on the air for nothing.
#ifndef MIDI_SEND_CLOCK
#define MIDI_SEND_CLOCK 0
#endif

// AtomS3 Lite RGB LED and button
#ifndef STATUS_LED_PIN
#define STATUS_LED_PIN 35
#endif
#ifndef BUTTON_PIN
#define BUTTON_PIN 41
#endif

// Milliseconds from `then` to `now`, never negative. A timestamp taken after `now` was read (in a
// message handler, or in the Wi-Fi task) is "0 ms ago", not 49 days ago: a plain `now - then`
// wraps round there and reads as a huge silence.
static inline uint32_t elapsed(uint32_t now, uint32_t then) {
  int32_t d = (int32_t)(now - then);
  return d > 0 ? (uint32_t)d : 0;
}

// Timing (ms)
#define DMX_REFRESH_MS 25          // resend the DMX packet at least this often (40 Hz)
#define RADIO_KEEPALIVE_MS 100     // resend unchanged frames over the air this often
#define HEARTBEAT_MS 1000
#define RECEIVER_ONLINE_MS 5500    // 5 missed heartbeats (0.4.2; 3 before): matches the app's offline
#define RECEIVER_SILENCE_MS 5000   // receiver outputs black after this long with no data
#define RECEIVER_LOST_MS 60000     // ...and the lost look (every light full, haze off) after this long without the node
#define LOST_CHUNK_MS 500          // node sends the receivers one chunk of the lost look this often
#define MAX_RECEIVERS 16
#define CHANNEL_MOVE_MS 400        // node keeps telling receivers about a channel change for this long
#define SCAN_AFTER_MS 10000        // receiver with nothing heard for this long starts looking on every channel
#define SCAN_DWELL_MS 300          // ...listening this long on each
#define UNIVERSE_FORGET_MS 10000   // node stops keeping a universe alive this long after its last frame
#define SCREEN_MS 500              // node screen refresh (only redrawn when something shown changed)
