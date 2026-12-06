// Host build of echo_guard.h for tests/test_firmware_echo.py. Prints one "case 0|1" line per check
// (1 = dropped as an echo).
#include <stdio.h>

#include "../include/echo_guard.h"

static void out(const char* name, bool v) { printf("%s %d\n", name, v ? 1 : 0); }

int main() {
  const uint8_t on10[3] = {0x90, 10, 100}, off10[3] = {0x80, 10, 64}, off10z[3] = {0x90, 10, 0};
  const uint8_t on11[3] = {0x90, 11, 100}, pc5[2] = {0xC0, 5}, pc5ch2[2] = {0xC1, 5}, cc[3] = {0xB0, 7, 90};
  {
    echo::Guard g;
    g.played(on10, 3, 1000);
    out("echo_within", g.is_echo(on10, 3, 1005));      // the THRU copy: dropped
    out("second_press", g.is_echo(on10, 3, 1010));     // a real second press: goes through
    g.played(on10, 3, 2000);
    out("after_window", g.is_echo(on10, 3, 2300));     // 300 ms later: a real press
    g.played(off10, 3, 3000);
    out("off_as_on_v0", g.is_echo(off10z, 3, 3004));   // note-off echoed as note-on velocity 0
    g.played(on10, 3, 4000);
    out("other_note", g.is_echo(on11, 3, 4002));
    g.played(pc5, 2, 5000);
    out("pc_other_channel", g.is_echo(pc5ch2, 2, 5001));
    out("pc_echo", g.is_echo(pc5, 2, 5001));
    g.played(cc, 3, 6000);
    out("cc_echo", g.is_echo(cc, 3, 6100));
    const uint8_t clock[1] = {0xF8};
    g.played(clock, 1, 7000);
    out("clock_never", g.is_echo(clock, 1, 7001));
  }
  {
    echo::Guard g;
    g.on = false;
    g.played(on10, 3, 1000);
    out("guard_off", g.is_echo(on10, 3, 1001));
  }
  {
    echo::Guard g;  // more than RING plays: the oldest are forgotten, the newest still match
    for (int i = 0; i < 20; i++) {
      const uint8_t m[3] = {0x90, (uint8_t)i, 100};
      g.played(m, 3, 100);
    }
    const uint8_t first[3] = {0x90, 0, 100}, last[3] = {0x90, 19, 100};
    out("ring_oldest", g.is_echo(first, 3, 110));
    out("ring_newest", g.is_echo(last, 3, 110));
  }
  return 0;
}
