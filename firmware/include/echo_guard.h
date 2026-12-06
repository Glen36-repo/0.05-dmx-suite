// MIDI node thru-loop guard (firmware 0.4.3, issue #72).
// Gear wired IN + OUT to one MIDI node with MIDI THRU / soft-thru on (HX Stomp, Kemper, Axe-FX, most
// pedalboards) sends what this node plays out of DIN OUT straight back into its DIN IN. Without a guard
// that copy goes on the radio as a new press: every pedal note reaches the laptop twice and toggles cancel.
// The guard remembers the last RING messages played out of DIN OUT; a message on DIN IN that matches one
// within window_ms is that copy coming back and is dropped. Each played message eats one echo, so a second
// real press of the same note within the window still goes through.
// Plain C++ (no Arduino): firmware/test/host_echo_check.cpp tests it on the host.
#pragma once

#include <stdint.h>

namespace echo {

class Guard {
 public:
  static constexpr uint8_t RING = 16;
  uint32_t window_ms = 250;
  bool on = true;

  // A whole message (1 to 3 bytes, status first) just went out of DIN OUT.
  void played(const uint8_t* m, uint8_t n, uint32_t now) {
    uint32_t k;
    if (!on || !key(m, n, k)) return;
    Entry& e = ring_[next_];
    e.key = k;
    e.at = now;
    e.live = true;
    next_ = (uint8_t)((next_ + 1) % RING);
  }

  // A whole message came in on DIN IN: true = it's our own DIN OUT coming back (drop it).
  bool is_echo(const uint8_t* m, uint8_t n, uint32_t now) {
    uint32_t k;
    if (!on || !key(m, n, k)) return false;
    for (uint8_t i = 0; i < RING; i++) {
      Entry& e = ring_[i];
      if (!e.live) continue;
      if ((uint32_t)(now - e.at) > window_ms) {
        e.live = false;
        continue;
      }
      if (e.key == k) {
        e.live = false;  // one echo per message played
        return true;
      }
    }
    return false;
  }

  // Same status / channel / data; note-on with velocity 0 counts as note-off, and a note-off's velocity is
  // ignored (THRU gear may turn 80 nn 40 into 90 nn 00). Real-time and system messages aren't guarded.
  static bool key(const uint8_t* m, uint8_t n, uint32_t& k) {
    if (!n || m[0] < 0x80 || m[0] >= 0xF0) return false;
    uint8_t st = m[0], hi = st & 0xF0, ch = st & 0x0F;
    uint8_t need = (hi == 0xC0 || hi == 0xD0) ? 2 : 3;
    if (n < need) return false;
    uint8_t d1 = m[1], d2 = need == 3 ? m[2] : 0;
    if (hi == 0x90 && d2 == 0) hi = 0x80;
    if (hi == 0x80) d2 = 0;
    k = ((uint32_t)(hi | ch) << 16) | ((uint32_t)d1 << 8) | d2;
    return true;
  }

 private:
  struct Entry {
    uint32_t key = 0, at = 0;
    bool live = false;
  };
  Entry ring_[RING];
  uint8_t next_ = 0;
};

}  // namespace echo
