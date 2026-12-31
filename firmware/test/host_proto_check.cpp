// Host build of proto.h for tests/test_firmware_proto.py. Prints one "name hex" line per case.
// The Python test builds the same cases with dmx_suite.node.protocol and compares.
#include <stddef.h>
#include <stdio.h>

#include "../include/proto.h"

using namespace proto;

static void hex(const char* name, const uint8_t* d, size_t n) {
  printf("%s ", name);
  for (size_t i = 0; i < n; i++) printf("%02x", d[i]);
  printf("\n");
}

int main() {
  static uint8_t out[MAX_PAYLOAD + 6];
  static uint8_t buf[MAX_PAYLOAD];

  const char* check = "123456789";
  uint8_t c[2];
  put16(c, crc16((const uint8_t*)check, 9));
  hex("crc", c, 2);

  const char* key = "0.05-dev-key-change-me";
  uint8_t f[4];
  put32(f, fnv1a32((const uint8_t*)key, strlen(key)));
  hex("fnv", f, 4);

  uint8_t tok[4];
  put32(tok, 0x12345678);
  hex("ping", out, encode(out, MSG_PING, tok, 4));

  // firmware 0.3: MIDI from a MIDI node (mac + two whole messages), and the byte-stream parser
  const uint8_t midi[11] = {0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x99, 36, 100, 0xC0, 5};
  hex("midi", out, encode(out, MSG_MIDI, midi, sizeof(midi)));
  printf("midi_known %d\n", (int)known_type(MSG_MIDI));
  {
    // note on, running status, clock in the middle of a message, active sensing, sysex, program change
    const uint8_t in[] = {0x99, 36, 100, 38, 0xF8, 90, 0xFE, 0xF0, 1, 2, 0xF7, 5, 0xC0, 7, 0xFA};
    radio::MidiStream s;
    uint8_t got[32], gn = 0, m[3];
    for (uint8_t b : in) {
      uint8_t k = s.push(b, m);
      memcpy(got + gn, m, k);
      gn += k;
    }
    hex("midi_stream", got, gn);
    radio::MidiDedupe d;
    const uint8_t a[6] = {1, 2, 3, 4, 5, 6}, b2[6] = {1, 2, 3, 4, 5, 7};
    const uint8_t* who[5] = {a, a, b2, a, a};  // new, repeat, another sender, next, repeat
    const uint8_t seqs[5] = {9, 9, 9, 10, 10};
    printf("midi_dedupe ");
    for (int i = 0; i < 5; i++) printf("%d", (int)d.fresh(who[i], seqs[i]));
    printf("\n");
  }

  // firmware 0.4 (v1.2): MIDI out from the laptop, a MIDI node's heartbeat tail, the DIN OUT source
  {
    const uint8_t m[5] = {0xB0, 40, 127, 0xC1, 3};
    hex("midi_send", out, encode(out, MSG_MIDI_SEND, m, sizeof(m)));
    printf("midi_send_known %d\n", (int)known_type(MSG_MIDI_SEND));
    Heartbeat hb = {};
    const uint8_t mac[6] = {0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5};
    memcpy(hb.mac, mac, 6);
    hb.node_type = MIDI;
    hb.fw[0] = 0; hb.fw[1] = 4; hb.fw[2] = 0;
    hb.uptime_s = 7;
    hb.rssi = -60;
    hb.loss_pct = LOSS_NA;
    hb.last_data_age_ms = AGE_NEVER;
    hb.universe = UNIVERSE_NONE;
    memcpy(hb.name, "HX", 2);
    MidiStats ms = {DIN_LAPTOP, 300, 2};
    uint8_t beat[sizeof(hb) + sizeof(ms)];
    memcpy(beat, &hb, sizeof(hb));
    memcpy(beat + sizeof(hb), &ms, sizeof(ms));
    hex("beat_midi", out, encode(out, MSG_HEARTBEAT, beat, sizeof(beat)));
    printf("din_out %d%d%d%d %d%d%d%d\n", din_plays_laptop(DIN_OFF), din_plays_laptop(DIN_LAPTOP), din_plays_laptop(DIN_NODES),
           din_plays_laptop(DIN_BOTH), din_plays_nodes(DIN_OFF), din_plays_nodes(DIN_LAPTOP), din_plays_nodes(DIN_NODES),
           din_plays_nodes(DIN_BOTH));
    printf("midi_to_head %d\n", (int)offsetof(radio::MidiTo, data));
    const uint8_t all[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
    printf("broadcast %d%d\n", (int)radio::is_broadcast(all), (int)radio::is_broadcast(mac));
  }

  // firmware 0.5 (v1.3): the lost look, from the laptop and as a receiver collects it
  {
    static uint8_t lost[1 + DMX_CHANNELS + 1];
    lost[0] = 2;
    memset(lost + 1, 0xFF, DMX_CHANNELS);
    lost[1 + DMX_CHANNELS] = 9;  // request id
    hex("set_lost", out, encode(out, MSG_SET_LOST_U, lost, sizeof(lost)));
    printf("set_lost_known %d\n", (int)known_type(MSG_SET_LOST_U));
    static radio::LostLook l;
    static uint8_t a[171], b[171];
    memset(a, 1, sizeof(a));
    memset(b, 2, sizeof(b));
    printf("lost_look ");
    l.add(5, 0, a, 171); l.add(5, 171, a, 171);
    printf("%d", (int)l.ready);  // a chunk short
    l.add(6, 342, b, 170);  // a new version: the old one's chunks don't count towards it
    printf("%d", (int)l.ready);
    l.add(6, 0, b, 171); l.add(6, 171, b, 171);
    printf("%d %d%d%d ", (int)l.ready, l.look[0], l.look[200], l.look[511]);
    l.add(7, 0, a, 171);  // part of the next: the whole one stays
    printf("%d%d ", (int)l.ready, l.look[0]);
    l.add(7, 400, a, 171);  // off the end: ignored
    l.clear();
    printf("%d\n", (int)l.ready);
  }

  buf[0] = 0;
  for (int i = 0; i < 512; i++) buf[1 + i] = i & 0xFF;
  hex("frame", out, encode(out, MSG_DMX_FRAME, buf, 513));

  // heartbeat record
  Heartbeat hb = {};
  for (int i = 0; i < 6; i++) hb.mac[i] = 0xA0 + i;
  hb.node_type = DMX_RX;
  hb.fw[0] = 0; hb.fw[1] = 1; hb.fw[2] = 2;
  hb.uptime_s = 3600;
  hb.rssi = -67;
  hb.loss_pct = 3;
  hb.last_data_age_ms = 25;
  hb.universe = 0;
  memcpy(hb.name, "Left bars", 9);
  hex("heartbeat", out, encode(out, MSG_HEARTBEAT, (const uint8_t*)&hb, sizeof(hb)));

  Status st = {};
  st.uptime_ms = 123456; st.frames_rx = 4000; st.frame_rate_x10 = 400; st.crc_errors = 2;
  st.other_errors = 1; st.mode = LIVE; st.receivers_online = 3; st.flags = FLAG_DEV_KEY; st.channel = 6;
  hex("status", out, encode(out, MSG_STATUS, (const uint8_t*)&st, sizeof(st)));

  // v1.1: ACK with a request id, SET_CHANNEL with one, request_len
  uint8_t ack[3] = {MSG_ASSIGN, ACK_OK, 42};
  hex("ack_req", out, encode(out, MSG_ACK, ack, 3));
  uint8_t ch[2] = {11, 7};
  hex("set_channel", out, encode(out, MSG_SET_CHANNEL, ch, 2));
  bool has_req = false;
  uint8_t req = 0;
  // one call per statement: the order printf's arguments are worked out in isn't fixed
  int exact = request_len(23, 23, ch, has_req, req);
  int plus_one = request_len(24, 23, ch, has_req, req);
  int plus_two = request_len(25, 23, ch, has_req, req);
  int exact_has_req = (request_len(23, 23, ch, has_req, req), (int)has_req);
  printf("request_len %d%d%d %d\n", exact, plus_one, plus_two, exact_has_req);

  // fallback look: parse then render at several times
  uint16_t addrs[] = {1, 4, 100};
  size_t n = 0;
  put16(buf + n, 1500); n += 2;
  put16(buf + n, 6); n += 2;
  buf[n++] = 200;
  buf[n++] = 3;
  for (uint16_t a : addrs) { put16(buf + n, a); n += 2; }
  for (int i = 0; i < 512; i++) buf[n + i] = 0;
  buf[n + 9] = 255;  // ch 10 dimmer
  n += 512;
  Fallback fb;
  if (fb.parse(buf, n) != ACK_OK) { printf("fallback parse failed\n"); return 1; }
  printf("fallback_size %u\n", Fallback::size(buf, n));
  static uint8_t fbu[1 + MAX_PAYLOAD];
  fbu[0] = 2;
  memcpy(fbu + 1, buf, n);
  fbu[1 + n] = 9;  // request id
  static uint8_t big[MAX_PAYLOAD + 6];
  size_t bn = encode(big, MSG_SET_FALLBACK_U, fbu, 1 + n + 1);
  hex("set_fallback_u_head", big, 12);
  hex("set_fallback_u_tail", big + bn - 4, 4);
  uint8_t frame[512];
  const uint32_t times[] = {0, 999, 1000, 2500, 5999, 6000, 123457};
  for (uint32_t t : times) {
    render_fallback(fb, t, frame);
    char name[32];
    snprintf(name, sizeof(name), "fallback_%u", t);
    hex(name, frame, 12);
    char name2[32];
    snprintf(name2, sizeof(name2), "fallback_%u_hi", t);
    hex(name2, frame + 99, 3);
  }

  // parser: garbage, a corrupted frame, then two good frames
  Parser p;
  uint8_t stream[64];
  size_t sn = 0;
  stream[sn++] = 0x00; stream[sn++] = START; stream[sn++] = 0x99;  // junk incl. a false start
  size_t m = encode(stream + sn, MSG_PING, tok, 4);
  stream[sn + 5] ^= 0xFF;  // corrupt payload
  sn += m;
  sn += encode(stream + sn, MSG_PING, tok, 4);
  sn += encode(stream + sn, MSG_STATUS_REQ, nullptr, 0);
  int good = 0;
  for (size_t i = 0; i < sn; i++) {
    p.push(stream[i]);
    while (p.next()) good++;
  }
  printf("parser good=%d crc_errors=%u\n", good, p.crc_errors);
  return 0;
}
