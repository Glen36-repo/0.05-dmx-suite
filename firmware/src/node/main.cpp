// 0.05 node: CoreS3 SE + Unit DMX (env node), or an AtomS3 Lite + Unit DMX standing in for it
// (env node_atom: NODE_ATOM, status LED and button instead of the screen and touch).
// USB serial frames from the laptop -> wired DMX + ESP-NOW to AtomS3 receivers.
// Relays receiver heartbeats to the laptop. Runs the stored fallback looks when the laptop is away.
// Protocol: docs/PROTOCOL.md (v1.1).
//
// Every universe the laptop sends is kept: its last frame (resent to the receivers as a keep-alive),
// its own radio sequence number (so receivers on one universe don't count another universe's
// packets as lost), and up to MAX_FALLBACKS universes have their own fallback look. Fallback and
// blackout cover every universe, not just the node's own.

#include <Arduino.h>
#if !defined(NODE_ATOM)
#include <M5Unified.h>
#endif
#include <Preferences.h>

#include "config.h"
#include "dmx_out.h"
#include "proto.h"
#include "radio.h"

using namespace proto;

static Parser parser;
static DmxOut dmx;
static Preferences prefs;

static uint8_t my_mac[6];
static char my_name[NAME_LEN] = {0};
static uint8_t my_universe = 0;
static uint32_t net_id;
static uint8_t channel = RADIO_CHANNEL;

// per universe
static uint8_t frames[MAX_UNIVERSES][DMX_CHANNELS];  // last frame sent to each universe
static uint32_t seen_ms[MAX_UNIVERSES];             // when the laptop last sent it (0 = never)
static uint8_t radio_seq[MAX_UNIVERSES];

// fallback looks: slot i is for universe fb_universe[i]
static Fallback fallbacks[MAX_FALLBACKS];
static uint8_t fb_universe[MAX_FALLBACKS];
static uint8_t n_fallbacks = 0;

static uint8_t out_frame[DMX_CHANNELS];
static Mode mode = FALLBACK;  // boot straight into the safe default
static uint32_t boot_ms, last_frame_ms = 0, fallback_start_ms = 0;
static bool have_frame = false;

static uint32_t frames_rx = 0, other_errors = 0;
static uint32_t rate_count = 0, rate_window_start = 0;
static uint16_t frame_rate_x10 = 0;
static uint32_t next_beat_ms = 0;
static uint32_t radio_last_ms = 0;
static uint32_t identify_until_ms = 0;

// a channel change: keep telling the receivers on the old channel, then move
static uint8_t move_to = 0;
static uint32_t move_at_ms = 0, move_next_tell_ms = 0;

// ------------------------------------------------------------------ receivers (filled from the Wi-Fi task)

struct Receiver {  // every board heard: DMX receivers and MIDI nodes
  uint8_t mac[6];
  uint32_t last_seen_ms;
  bool announced;
  uint8_t type;  // NodeType from its heartbeat
  char name[NAME_LEN];
  int8_t rssi;
  uint8_t loss_pct;
  uint32_t midi_count;  // MIDI packets passed on from it
  uint32_t midi_ms;     // when the last one came (0 = never)
};

// BLACKOUT held from the node's own screen: the laptop's frames are ignored until it is released.
static bool local_blackout = false;
// the last MIDI message passed on (not note-offs), for the screen
static uint8_t last_midi[3] = {0, 0, 0};
static int last_midi_from = -1;  // index into receivers
static Receiver receivers[MAX_RECEIVERS];
static int n_receivers = 0;

static constexpr int BEAT_QUEUE = 16;
static Heartbeat beat_queue[BEAT_QUEUE];
static volatile int beat_head = 0, beat_tail = 0;
static portMUX_TYPE beat_mux = portMUX_INITIALIZER_UNLOCKED;

// MIDI heard by the MIDI nodes, on its way to the laptop (firmware 0.3)
struct MidiIn {
  uint8_t mac[6];
  uint8_t len;
  uint8_t data[MIDI_MAX];
};
static constexpr int MIDI_QUEUE = 16;
static MidiIn midi_queue[MIDI_QUEUE];
static volatile int midi_head = 0, midi_tail = 0;
static radio::MidiDedupe midi_dedupe;  // Wi-Fi task only

static void on_radio(const uint8_t* mac, const uint8_t* data, int len) {
  if (!radio::valid(data, len, net_id)) return;
  const radio::Header* h = (const radio::Header*)data;
  if (h->kind == radio::MIDI_MSG) {
    const int head = (int)offsetof(radio::MidiMsg, data);
    if (len < head) return;
    const radio::MidiMsg* m = (const radio::MidiMsg*)data;
    if (!m->len || m->len > MIDI_MAX || len < head + m->len) return;
    if (!midi_dedupe.fresh(mac, m->seq)) return;  // each packet is sent a few times
    portENTER_CRITICAL(&beat_mux);
    int next = (midi_head + 1) % MIDI_QUEUE;
    if (next != midi_tail) {  // drop if full
      MidiIn& q = midi_queue[midi_head];
      memcpy(q.mac, mac, 6);
      q.len = m->len;
      memcpy(q.data, m->data, m->len);
      midi_head = next;
    }
    portEXIT_CRITICAL(&beat_mux);
    return;
  }
  if (h->kind != radio::HEARTBEAT || len != (int)sizeof(radio::Beat)) return;
  portENTER_CRITICAL(&beat_mux);
  int next = (beat_head + 1) % BEAT_QUEUE;
  if (next != beat_tail) {  // drop if full
    beat_queue[beat_head] = ((const radio::Beat*)data)->hb;
    beat_head = next;
  }
  portEXIT_CRITICAL(&beat_mux);
}

static Receiver* find_receiver(const uint8_t* mac) {
  for (int i = 0; i < n_receivers; i++)
    if (!memcmp(receivers[i].mac, mac, 6)) return &receivers[i];
  return nullptr;
}

// ------------------------------------------------------------------ USB out

static void usb_send(uint8_t type, const void* payload, uint16_t len) {
  static uint8_t buf[MAX_PAYLOAD + 6];
  size_t n = encode(buf, type, (const uint8_t*)payload, len);
  if (Serial.availableForWrite() >= (int)n) Serial.write(buf, n);  // never block DMX on a dead USB link
}

static void send_ack(uint8_t type, uint8_t code, bool has_req = false, uint8_t req = 0) {
  if (code != ACK_OK) other_errors++;
  uint8_t p[3] = {type, code, req};
  usb_send(MSG_ACK, p, has_req ? 3 : 2);  // v1.1: the request id comes back when one was sent
}

static void usb_log(const char* msg) { usb_send(MSG_LOG, msg, strlen(msg)); }

static bool is_online(const Receiver& r, uint32_t now) { return elapsed(now, r.last_seen_ms) < RECEIVER_ONLINE_MS; }

// Boards of one kind (DMX_RX or MIDI) heard so far, and how many of them are online.
static uint8_t count_nodes(uint8_t type, bool online_only) {
  uint8_t n = 0;
  uint32_t now = millis();
  for (int i = 0; i < n_receivers; i++)
    if (receivers[i].type == type && (!online_only || is_online(receivers[i], now))) n++;
  return n;
}

static uint8_t receivers_online() { return count_nodes(DMX_RX, true); }  // MIDI nodes aren't receivers

static uint8_t status_flags() {
  uint8_t f = (PAIRING_KEY_DEV ? FLAG_DEV_KEY : 0) | (dmx.ok() ? 0 : FLAG_DMX_FAIL);
#if defined(NODE_ATOM)
  f |= FLAG_NO_SCREEN;
#endif
  return f;
}

static void send_status() {
  Status s;
  s.uptime_ms = millis() - boot_ms;
  s.frames_rx = frames_rx;
  s.frame_rate_x10 = frame_rate_x10;
  s.crc_errors = parser.crc_errors;
  s.other_errors = other_errors;
  s.mode = mode;
  s.receivers_online = receivers_online();
  s.flags = status_flags();
  s.channel = channel;
  usb_send(MSG_STATUS, &s, sizeof(s));
}

static void send_own_beat(bool announce) {
  Heartbeat hb = {};
  memcpy(hb.mac, my_mac, 6);
  hb.node_type = DMX_TX;
  hb.fw[0] = FW_MAJOR; hb.fw[1] = FW_MINOR; hb.fw[2] = FW_PATCH;
  hb.uptime_s = (millis() - boot_ms) / 1000;
  hb.rssi = RSSI_NA;
  hb.loss_pct = LOSS_NA;
  hb.last_data_age_ms = have_frame ? elapsed(millis(), last_frame_ms) : AGE_NEVER;
  hb.universe = my_universe;
  memcpy(hb.name, my_name, NAME_LEN);
  usb_send(announce ? MSG_ANNOUNCE : MSG_HEARTBEAT, &hb, sizeof(hb));
}

// ------------------------------------------------------------------ radio out

static void radio_frame(uint8_t universe, const uint8_t* ch) {
  if (universe >= MAX_UNIVERSES) return;
  radio::DmxChunk c;
  radio::header(c.h, radio::DMX_CHUNK, net_id);
  c.universe = universe;
  c.seq = radio_seq[universe]++;  // per universe: receivers count gaps in their own universe only
  for (uint16_t off = 0; off < DMX_CHANNELS; off += radio::CHUNK_SIZE) {
    uint16_t len = min<uint16_t>(radio::CHUNK_SIZE, DMX_CHANNELS - off);
    c.offset = off;
    c.len = len;
    memcpy(c.data, ch + off, len);
    if (!radio_link::send(&c, offsetof(radio::DmxChunk, data) + len)) other_errors++;
  }
  radio_last_ms = millis();
}

// universes to keep alive: sent by the laptop lately, or with a fallback look of their own
static bool universe_active(uint8_t u, uint32_t now) {
  if (seen_ms[u] && elapsed(now, seen_ms[u]) < UNIVERSE_FORGET_MS) return true;
  for (uint8_t i = 0; i < n_fallbacks; i++)
    if (fb_universe[i] == u) return true;
  return false;
}

static Fallback* fallback_for(uint8_t u) {
  for (uint8_t i = 0; i < n_fallbacks; i++)
    if (fb_universe[i] == u) return &fallbacks[i];
  return nullptr;
}

static void tell_channel(uint8_t ch) {
  radio::SetChannel m;
  radio::header(m.h, radio::SET_CHANNEL, net_id);
  m.channel = ch;
  radio_link::send(&m, sizeof(m));
}

// ------------------------------------------------------------------ storage

static void load_prefs() {
  prefs.begin("node", true);
  prefs.getBytes("name", my_name, NAME_LEN);
  my_universe = prefs.getUChar("universe", 0);
  channel = prefs.getUChar("channel", RADIO_CHANNEL);
  if (!radio_link::valid_channel(channel)) channel = RADIO_CHANNEL;
  static uint8_t buf[1 + MAX_PAYLOAD];
  char key[4] = "fb0";
  for (uint8_t i = 0; i < MAX_FALLBACKS; i++) {
    key[2] = '0' + i;
    size_t len = prefs.getBytesLength(key);
    if (!len || len > sizeof(buf)) continue;
    prefs.getBytes(key, buf, len);
    if (fallbacks[n_fallbacks].parse(buf + 1, len - 1) == ACK_OK) fb_universe[n_fallbacks++] = buf[0];
  }
  if (!n_fallbacks) {  // firmware 0.1 kept one look, for the node's own universe
    size_t len = prefs.getBytesLength("fallback");
    if (len && len <= MAX_PAYLOAD) {
      prefs.getBytes("fallback", buf, len);
      if (fallbacks[0].parse(buf, len) == ACK_OK) fb_universe[n_fallbacks++] = my_universe;
    }
  }
  prefs.end();
}

static bool save_bytes(const char* key, const void* data, size_t len) {
  prefs.begin("node", false);
  bool ok = prefs.putBytes(key, data, len) == len;
  prefs.end();
  return ok;
}

// Store a fallback look for one universe (replacing its old one). Returns an AckCode.
static uint8_t set_fallback(uint8_t universe, const uint8_t* p, uint16_t len) {
  if (universe >= MAX_UNIVERSES) return ACK_BAD_VALUE;
  Fallback fb;
  uint8_t code = fb.parse(p, len);
  if (code != ACK_OK) return code;
  uint8_t slot = MAX_FALLBACKS;
  for (uint8_t i = 0; i < n_fallbacks; i++)
    if (fb_universe[i] == universe) slot = i;
  if (slot == MAX_FALLBACKS) {
    if (n_fallbacks == MAX_FALLBACKS) return ACK_BAD_VALUE;  // full: the laptop says which universes
    slot = n_fallbacks;
  }
  static uint8_t buf[1 + MAX_PAYLOAD];
  buf[0] = universe;
  memcpy(buf + 1, p, len);
  char key[4] = {'f', 'b', (char)('0' + slot), 0};
  if (!save_bytes(key, buf, len + 1)) return ACK_STORAGE_ERROR;
  fallbacks[slot] = fb;
  fb_universe[slot] = universe;
  if (slot == n_fallbacks) n_fallbacks++;
  return ACK_OK;
}

// ------------------------------------------------------------------ USB in

static void handle(uint8_t type, const uint8_t* p, uint16_t len) {
  uint32_t now = millis();
  bool has_req = false;
  uint8_t req = 0;
  switch (type) {
    case MSG_DMX_FRAME: {
      if (len < 2 || len > 1 + DMX_CHANNELS) return send_ack(type, ACK_BAD_LENGTH);
      uint8_t universe = p[0];
      static uint8_t frame[DMX_CHANNELS];
      memset(frame, 0, sizeof(frame));
      memcpy(frame, p + 1, len - 1);
      frames_rx++;
      rate_count++;
      have_frame = true;
      last_frame_ms = now;
      if (local_blackout) return;  // held dark from the screen: counted, not shown
      mode = LIVE;
      if (universe == my_universe) dmx.set(frame);  // immediate: drum hits don't wait for the tick
      if (universe < MAX_UNIVERSES) {
        memcpy(frames[universe], frame, DMX_CHANNELS);
        seen_ms[universe] = now ? now : 1;
        radio_frame(universe, frame);  // receivers on that universe
      }
      return;
    }
    case MSG_BLACKOUT: {
      if (len != 1) return send_ack(type, ACK_BAD_LENGTH);
      static const uint8_t black[DMX_CHANNELS] = {0};
      mode = BLACKOUT_MODE;
      have_frame = true;
      last_frame_ms = now;
      for (uint8_t u = 0; u < MAX_UNIVERSES; u++) {
        if (p[0] != UNIVERSE_ALL && p[0] != u) continue;
        memset(frames[u], 0, DMX_CHANNELS);  // the keep-alive goes on sending black
        if (u == my_universe) dmx.set(frames[u]);
        if (p[0] == u || universe_active(u, now)) radio_frame(u, black);  // every universe, not just ours
      }
      return;
    }
    case MSG_PING:
      if (len != 4) return send_ack(type, ACK_BAD_LENGTH);
      usb_send(MSG_PONG, p, 4);
      return;
    case MSG_STATUS_REQ:
      send_status();
      return;
    case MSG_SET_FALLBACK: {  // v1: the node's own universe
      uint16_t want = Fallback::size(p, len);
      if (!want || !request_len(len, want, p, has_req, req)) return send_ack(type, ACK_BAD_LENGTH);
      return send_ack(type, set_fallback(my_universe, p, want), has_req, req);
    }
    case MSG_SET_FALLBACK_U: {
      uint16_t want = len ? Fallback::size(p + 1, len - 1) : 0;
      if (!want || !request_len(len, want + 1, p, has_req, req)) return send_ack(type, ACK_BAD_LENGTH);
      return send_ack(type, set_fallback(p[0], p + 1, want), has_req, req);
    }
    case MSG_SET_CHANNEL: {
      if (!request_len(len, 1, p, has_req, req)) return send_ack(type, ACK_BAD_LENGTH);
      if (!radio_link::valid_channel(p[0])) return send_ack(type, ACK_BAD_VALUE, has_req, req);
      if (p[0] != channel) {
        prefs.begin("node", false);
        bool ok = prefs.putUChar("channel", p[0]);
        prefs.end();
        if (!ok) return send_ack(type, ACK_STORAGE_ERROR, has_req, req);
        move_to = p[0];  // tell the receivers on this channel first, then move (loop)
        move_at_ms = now + CHANNEL_MOVE_MS;
        move_next_tell_ms = now;
      }
      return send_ack(type, ACK_OK, has_req, req);
    }
    case MSG_ASSIGN: {
      if (!request_len(len, 6 + 1 + NAME_LEN, p, has_req, req)) return send_ack(type, ACK_BAD_LENGTH);
      if (!memcmp(p, my_mac, 6)) {
        memcpy(my_name, p + 7, NAME_LEN);
        my_universe = p[6] == UNIVERSE_NONE ? 0 : p[6];
        prefs.begin("node", false);
        bool ok = prefs.putBytes("name", my_name, NAME_LEN) == NAME_LEN && prefs.putUChar("universe", my_universe);
        prefs.end();
        return send_ack(type, ok ? ACK_OK : ACK_STORAGE_ERROR, has_req, req);
      }
      if (!find_receiver(p)) return send_ack(type, ACK_UNKNOWN_TARGET, has_req, req);
      radio::Assign a;
      radio::header(a.h, radio::ASSIGN, net_id);
      memcpy(a.mac, p, 6);
      a.universe = p[6];
      memcpy(a.name, p + 7, NAME_LEN);
      for (int i = 0; i < 3; i++) radio_link::send(&a, sizeof(a));  // broadcast is unacknowledged: repeat
      return send_ack(type, ACK_OK, has_req, req);  // the receiver's next heartbeat confirms it
    }
    case MSG_IDENTIFY: {
      if (!request_len(len, 7, p, has_req, req)) return send_ack(type, ACK_BAD_LENGTH);
      if (!memcmp(p, my_mac, 6)) {
        identify_until_ms = now + p[6] * 1000UL;  // the screen (or LED) flashes
        return send_ack(type, ACK_OK, has_req, req);
      }
      if (!find_receiver(p)) return send_ack(type, ACK_UNKNOWN_TARGET, has_req, req);
      radio::Identify m;
      radio::header(m.h, radio::IDENTIFY, net_id);
      memcpy(m.mac, p, 6);
      m.seconds = p[6];
      for (int i = 0; i < 3; i++) radio_link::send(&m, sizeof(m));
      return send_ack(type, ACK_OK, has_req, req);
    }
    default:
      return send_ack(type, ACK_UNKNOWN_TYPE);
  }
}

// ------------------------------------------------------------------ screen (CoreS3) / status LED (AtomS3 Lite)

#if defined(NODE_ATOM)

static void led(uint8_t r, uint8_t g, uint8_t b) {
  static uint32_t last = 0xFFFFFFFF;
  uint32_t rgb = ((uint32_t)r << 16) | ((uint32_t)g << 8) | b;
  if (rgb == last) return;  // only write the LED when it changes
  last = rgb;
  neopixelWrite(STATUS_LED_PIN, r, g, b);
}

// green = LIVE, amber = FALLBACK, red = BLACKOUT, red fast blink = DMX output failed,
// white flashing = identify, cyan blip every 2 s = development pairing key.
static void show_status(uint32_t now) {
  if ((int32_t)(identify_until_ms - now) > 0) {
    bool on = (now / 150) % 2;
    led(on * 60, on * 60, on * 60);
  } else if (!dmx.ok()) {
    bool on = (now / 100) % 2;
    led(on * 60, 0, 0);
  } else if (PAIRING_KEY_DEV && now % 2000 < 120) {
    led(0, 40, 40);
  } else if (mode == LIVE) {
    led(0, 30, 0);
  } else if (mode == FALLBACK) {
    led(40, 18, 0);
  } else {
    led(40, 0, 0);
  }
}

static void board_begin() {
  neopixelWrite(STATUS_LED_PIN, 20, 20, 0);  // yellow: booting
  pinMode(BUTTON_PIN, INPUT_PULLUP);
}

static void board_update(uint32_t now) {
  static bool was_down = false;
  bool down = digitalRead(BUTTON_PIN) == LOW;
  if (down && !was_down) identify_until_ms = now + 3000;  // press: show it's alive
  was_down = down;
}

#else

// CoreS3 screen (320 x 240). It is drawn in small pieces, and a piece only when what it shows
// changed, so a redraw is a few milliseconds of SPI and can't hold up a DMX frame or a drum hit.
//   banner   filled in the mode's colour: 0.05, the node's name / universe / firmware, and
//            LIVE (green) / FALLBACK (amber) / BLACKOUT (red)
//   info     D 4/5 M 2/2 40fps Ch1     boards online / heard, frame rate, radio channel
//   list     one line per board: status dot (green online, yellow weak, red offline; cyan flash
//            on a MIDI message), D = DMX receiver or M = MIDI node, name (or the end of its MAC),
//            signal bars, then loss % (DMX) or MIDI packets passed on (#)
//   MIDI     the last MIDI message passed on, in words
//   buttons  BLACKOUT: hold to black the rig out from here, tap LIGHTS ON to release.
//            IDENTIFY: every board flashes for 5 s.
// A tap on the list shows the next page of boards. Identify from the laptop flashes the whole screen.
static constexpr int LIST_ROWS = 7;
static constexpr int16_t BANNER_H = 40, INFO_Y = 44, LIST_Y = 64, ROW_H = 18, MIDI_Y = 192, BTN_Y = 211, BTN_H = 29;
static constexpr uint16_t GREY = 0x4208;
static uint8_t list_page = 0;
static bool screen_stale = true;  // nothing on the glass can be trusted: wipe and draw every piece

struct TextSlot {
  char text[28];
  uint16_t colour;
};
static TextSlot slots[2];  // 0 = info line, 1 = MIDI line

static void put_text(int slot, int16_t y, uint16_t colour, const char* fmt, ...) {
  TextSlot want;
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(want.text, sizeof(want.text), fmt, ap);
  va_end(ap);
  want.colour = colour;
  if (!screen_stale && want.colour == slots[slot].colour && !strcmp(want.text, slots[slot].text)) return;
  slots[slot] = want;
  auto& d = M5.Display;
  d.startWrite();
  d.fillRect(0, y, d.width(), ROW_H, TFT_BLACK);
  d.setTextSize(2);
  d.setTextColor(colour, TFT_BLACK);
  d.setCursor(6, y);
  d.print(want.text);
  d.endWrite();
}

static void draw_banner() {
  static char last[48] = "";
  static const char* modes[] = {"LIVE", "FALLBACK", "BLACKOUT"};
  char key[48];
  snprintf(key, sizeof(key), "%d|%d|%.16s|%u", (int)mode, (int)local_blackout, my_name, my_universe);
  if (!screen_stale && !strcmp(key, last)) return;
  strcpy(last, key);
  uint16_t bg = mode == LIVE ? TFT_GREEN : mode == FALLBACK ? TFT_ORANGE : TFT_RED;
  auto& d = M5.Display;
  d.startWrite();
  d.fillRect(0, 0, d.width(), BANNER_H, bg);
  d.setTextColor(TFT_BLACK, bg);
  d.setTextSize(3);
  d.setCursor(6, 8);
  d.print("0.05");
  d.setTextSize(1);
  d.setCursor(86, 8);
  d.printf("%.13s", my_name[0] ? my_name : "(new node)");
  d.setCursor(86, 22);
  if (local_blackout)
    d.print("screen hold");
  else
    d.printf("U%u  v%d.%d.%d", my_universe, FW_MAJOR, FW_MINOR, FW_PATCH);
  const char* m = modes[mode];
  d.setTextSize(3);
  d.setCursor(d.width() - 6 - 18 * (int)strlen(m), 8);
  d.print(m);
  d.endWrite();
}

struct ListRow {
  char text[24];
  char right[8];
  uint8_t bars;     // 0..4
  uint16_t colour;  // the board's status colour (text, bars, dot at rest)
  uint16_t dot;     // what the dot shows now (cyan while MIDI is arriving)
  int8_t idx;       // receivers[] index, -1 = not a board (blank line, hint or warning)
};
static ListRow list_shown[LIST_ROWS];

static uint8_t signal_bars(int8_t rssi) {
  if (rssi == RSSI_NA) return 0;
  return rssi >= -55 ? 4 : rssi >= -67 ? 3 : rssi >= -75 ? 2 : rssi >= -85 ? 1 : 0;
}

static void draw_dot(int k, uint16_t colour) {
  M5.Display.fillCircle(9, LIST_Y + k * ROW_H + 7, 5, colour);
  list_shown[k].dot = colour;
}

static void put_list(int k, const ListRow& want) {
  ListRow& have = list_shown[k];
  if (!screen_stale && have.idx == want.idx && have.bars == want.bars && have.colour == want.colour &&
      !strcmp(have.text, want.text) && !strcmp(have.right, want.right))
    return;
  int16_t y = LIST_Y + k * ROW_H;
  auto& d = M5.Display;
  d.startWrite();
  d.fillRect(0, y, d.width(), ROW_H, TFT_BLACK);
  d.setTextSize(2);
  d.setTextColor(want.colour, TFT_BLACK);
  if (want.idx >= 0) {
    d.fillCircle(9, y + 7, 5, want.colour);
    d.setCursor(20, y);
    d.print(want.text);
    for (int b = 0; b < 4; b++) {
      int h = 4 + 4 * b;
      d.fillRect(206 + 7 * b, y + 15 - h, 5, h, b < want.bars ? want.colour : GREY);
    }
    d.setCursor(242, y);
    d.print(want.right);
  } else if (want.text[0]) {
    d.setCursor(6, y);
    d.print(want.text);
  }
  d.endWrite();
  have = want;
  have.dot = want.colour;
}

// The dot of a MIDI node flashes cyan while messages arrive. Checked on every pass: it is one
// small circle, and only when it changes.
static void update_dots(uint32_t now) {
  for (int k = 0; k < LIST_ROWS; k++) {
    const ListRow& row = list_shown[k];
    if (row.idx < 0 || row.idx >= n_receivers) continue;
    const Receiver& r = receivers[row.idx];
    bool active = r.type == MIDI && r.midi_ms && elapsed(now, r.midi_ms) < 120;
    uint16_t want = active ? TFT_CYAN : row.colour;
    if (want != row.dot) draw_dot(k, want);
  }
}

static void board_name(const Receiver& r, char* out /*NAME_LEN + 1*/) {
  if (r.name[0]) {
    memcpy(out, r.name, NAME_LEN);
    out[NAME_LEN] = 0;
  } else {
    snprintf(out, NAME_LEN + 1, "(%02X:%02X:%02X)", r.mac[3], r.mac[4], r.mac[5]);
  }
}

// "Note 36 ch10", "PC 5 ch1", "CC 7=127 ch1"
static void midi_words(const uint8_t* m, char* out, size_t size) {
  uint8_t hi = m[0] & 0xF0, ch = (m[0] & 0x0F) + 1;
  if (hi == 0x90) snprintf(out, size, "Note %u ch%u", m[1], ch);
  else if (hi == 0xC0) snprintf(out, size, "PC %u ch%u", m[1], ch);
  else if (hi == 0xB0) snprintf(out, size, "CC %u=%u ch%u", m[1], m[2], ch);
  else if (hi == 0xE0) snprintf(out, size, "Bend ch%u", ch);
  else if (hi == 0xA0 || hi == 0xD0) snprintf(out, size, "Pressure ch%u", ch);
  else if (m[0] == 0xFA) snprintf(out, size, "Start");
  else if (m[0] == 0xFB) snprintf(out, size, "Continue");
  else if (m[0] == 0xFC) snprintf(out, size, "Stop");
  else snprintf(out, size, "%02X", m[0]);
}

static void draw_buttons() {
  static int last = -1;
  int state = local_blackout ? 1 : 0;
  if (!screen_stale && state == last) return;
  last = state;
  auto& d = M5.Display;
  const int16_t w = 152;
  d.startWrite();
  // BLACKOUT / LIGHTS ON
  uint16_t fg = local_blackout ? TFT_BLACK : TFT_RED, bg = local_blackout ? TFT_RED : TFT_BLACK;
  d.fillRoundRect(4, BTN_Y, w, BTN_H, 5, bg);
  d.drawRoundRect(4, BTN_Y, w, BTN_H, 5, TFT_RED);
  const char* label = local_blackout ? "LIGHTS ON" : "BLACKOUT";
  const char* hint = local_blackout ? "tap" : "hold";
  d.setTextColor(fg, bg);
  d.setTextSize(2);
  d.setCursor(4 + (w - 12 * (int)strlen(label)) / 2, BTN_Y + 3);
  d.print(label);
  d.setTextSize(1);
  d.setCursor(4 + (w - 6 * (int)strlen(hint)) / 2, BTN_Y + 20);
  d.print(hint);
  // IDENTIFY
  d.fillRoundRect(164, BTN_Y, w, BTN_H, 5, TFT_BLACK);
  d.drawRoundRect(164, BTN_Y, w, BTN_H, 5, TFT_CYAN);
  d.setTextColor(TFT_CYAN, TFT_BLACK);
  d.setTextSize(2);
  d.setCursor(164 + (w - 12 * 8) / 2, BTN_Y + 3);
  d.print("IDENTIFY");
  d.setTextSize(1);
  d.setCursor(164 + (w - 6 * 17) / 2, BTN_Y + 20);
  d.print("flash every board");
  d.endWrite();
}

static void draw_screen(uint32_t now) {
  static uint32_t next_ms = 0, next_fast_ms = 0;
  static bool was_ident = false;
  auto& d = M5.Display;
  bool ident = (int32_t)(identify_until_ms - now) > 0;
  if (ident) {  // identify from the laptop: flash the whole screen
    static int last_phase = -1;
    int phase = (now / 250) % 2;
    if (!was_ident || phase != last_phase) d.fillScreen(phase ? TFT_WHITE : TFT_BLACK);
    last_phase = phase;
    was_ident = true;
    return;
  }
  if (was_ident) {
    was_ident = false;
    screen_stale = true;
    next_ms = next_fast_ms = now;
  }
  if (!screen_stale) update_dots(now);
  if ((int32_t)(now - next_fast_ms) >= 0 && !screen_stale) {  // mode and buttons: seen within 100 ms
    next_fast_ms = now + 100;
    draw_banner();
    draw_buttons();
  }
  if ((int32_t)(now - next_ms) < 0) return;
  next_ms = now + SCREEN_MS;
  if (screen_stale) {
    d.fillScreen(TFT_BLACK);
    for (ListRow& row : list_shown) row.idx = -1;
    draw_banner();
    draw_buttons();
  }

  // the last list line gives way to a warning
  const char* warn = !dmx.ok() ? "DMX OUTPUT FAILED" : PAIRING_KEY_DEV ? "DEV PAIRING KEY" : nullptr;
  int rows = warn ? LIST_ROWS - 1 : LIST_ROWS;
  int pages = max(1, (n_receivers + rows - 1) / rows);
  if (list_page >= pages) list_page = 0;
  char page[16] = "";
  if (pages > 1) snprintf(page, sizeof(page), " %u/%d", list_page + 1, pages);
  put_text(0, INFO_Y, TFT_CYAN, "D %u/%u M %u/%u %ufps Ch%u%s", count_nodes(DMX_RX, true),
           count_nodes(DMX_RX, false), count_nodes(MIDI, true), count_nodes(MIDI, false), frame_rate_x10 / 10, channel,
           page);

  for (int k = 0; k < LIST_ROWS; k++) {
    ListRow want = {};
    want.idx = -1;
    want.colour = TFT_WHITE;
    int i = list_page * rows + k;
    if (k == rows && warn) {
      snprintf(want.text, sizeof(want.text), "%s", warn);
      want.colour = !dmx.ok() ? TFT_RED : TFT_YELLOW;
    } else if (i >= n_receivers) {
      if (k == 0 && !n_receivers) snprintf(want.text, sizeof(want.text), "no boards heard yet");
    } else {
      const Receiver& r = receivers[i];
      char name[NAME_LEN + 1];
      board_name(r, name);
      bool midi = r.type == MIDI;
      bool online = is_online(r, now);
      bool weak = (r.rssi != RSSI_NA && r.rssi < -80) || (!midi && r.loss_pct != LOSS_NA && r.loss_pct > 10);
      want.idx = (int8_t)i;
      want.colour = !online ? TFT_RED : weak ? TFT_YELLOW : TFT_GREEN;
      want.bars = online ? signal_bars(r.rssi) : 0;
      snprintf(want.text, sizeof(want.text), "%c %-13.13s", midi ? 'M' : 'D', name);
      if (!online) snprintf(want.right, sizeof(want.right), "off");
      else if (midi) snprintf(want.right, sizeof(want.right), "#%lu", (unsigned long)(r.midi_count % 10000));
      else if (r.loss_pct == LOSS_NA) snprintf(want.right, sizeof(want.right), "--");
      else snprintf(want.right, sizeof(want.right), "%u%%", r.loss_pct);
    }
    put_list(k, want);
  }

  if (last_midi_from >= 0 && last_midi_from < n_receivers) {
    char name[NAME_LEN + 1], words[20];
    board_name(receivers[last_midi_from], name);
    midi_words(last_midi, words, sizeof(words));
    put_text(1, MIDI_Y, TFT_WHITE, "%.8s: %s", name, words);
  } else {
    put_text(1, MIDI_Y, GREY, count_nodes(MIDI, false) ? "MIDI: nothing yet" : "");
  }
  screen_stale = false;
}

static void show_status(uint32_t now) { draw_screen(now); }

static void board_begin() {
  auto cfg = M5.config();
  cfg.output_power = true;  // 5 V out on the Grove ports: the Unit DMX on PORT.C needs it
  cfg.serial_baudrate = 0;  // USB CDC below
  M5.begin(cfg);
  M5.Display.setRotation(1);
}

// BLACKOUT held from the screen: black on every universe now, and the laptop's frames are ignored
// until it is released.
static void hold_blackout() {
  uint8_t all = UNIVERSE_ALL;
  handle(MSG_BLACKOUT, &all, 1);
  local_blackout = true;
  usb_log("BLACKOUT held from the node screen: tap LIGHTS ON on the node to release");
}

static void release_blackout(uint32_t now) {
  local_blackout = false;
  usb_log("screen BLACKOUT released");
  if (have_frame && elapsed(now, last_frame_ms) < 500) return;  // laptop still sending: its next frame goes LIVE
  mode = FALLBACK;
  fallback_start_ms = now;
}

static void identify_all() {
  for (int i = 0; i < n_receivers; i++) {
    radio::Identify m;
    radio::header(m.h, radio::IDENTIFY, net_id);
    memcpy(m.mac, receivers[i].mac, 6);
    m.seconds = 5;
    for (int k = 0; k < 2; k++) radio_link::send(&m, sizeof(m));  // broadcast is unacknowledged: repeat
  }
}

static void board_update(uint32_t now) {
  M5.update();
  if (!M5.Touch.getCount()) return;
  auto t = M5.Touch.getDetail();
  bool buttons = t.y >= BTN_Y - 4;
  if (buttons && t.x < 160) {
    if (local_blackout) {
      if (t.wasPressed()) release_blackout(now);
    } else if (t.wasHold()) {  // a hold, so a brush against the screen can't black the rig out
      hold_blackout();
    }
  } else if (buttons) {
    if (t.wasPressed()) identify_all();
  } else if (t.wasPressed()) {
    list_page++;  // next page of boards
  }
}

#endif

// ------------------------------------------------------------------ main

void setup() {
  boot_ms = millis();
  board_begin();
  Serial.setTxTimeoutMs(0);
  Serial.setRxBufferSize(4096);
  Serial.begin(115200);
  net_id = radio_link::net_id();
  load_prefs();
  if (!radio_link::begin(on_radio, channel)) other_errors++;
  radio_link::own_mac(my_mac);
  if (!dmx.begin()) other_errors++;
  fallback_start_ms = millis();
  send_own_beat(true);
  if (!dmx.ok()) usb_log("DMX driver failed to start: check DMX_TX_PIN / DMX_RX_PIN");
  if (PAIRING_KEY_DEV) usb_log("built with the development pairing key: set PAIRING_KEY for the gig");
}

void loop() {
  uint32_t now = millis();
  board_update(now);

  // USB in: drain everything available, handle each complete message immediately
  int n = Serial.available();
  while (n-- > 0) {
    parser.push(Serial.read());
    while (parser.next()) handle(parser.type, parser.payload, parser.len);
  }
  now = millis();  // the handlers stamp their own, later, time: everything below must not be older than that

  // channel change: tell the receivers a few times on the old channel, then move
  if (move_to) {
    if ((int32_t)(now - move_next_tell_ms) >= 0) {
      tell_channel(move_to);
      move_next_tell_ms = now + 50;
    }
    if ((int32_t)(now - move_at_ms) >= 0) {
      channel = move_to;
      move_to = 0;
      radio_link::set_channel(channel);
    }
  }

  // live -> fallback when the laptop goes quiet (blackout stays black: it's the panic button)
  Fallback* own = fallback_for(my_universe);
  uint16_t hold = own ? own->hold_ms : 2000;
  if (mode == LIVE && have_frame && elapsed(now, last_frame_ms) > hold) {
    mode = FALLBACK;
    fallback_start_ms = now;
    usb_log("no frames: fallback look running");
  }
  if (mode == FALLBACK && elapsed(now, radio_last_ms) >= DMX_REFRESH_MS) {
    for (uint8_t u = 0; u < MAX_UNIVERSES; u++) {  // every universe: its own look, or black
      if (u != my_universe && !universe_active(u, now)) continue;
      Fallback* fb = fallback_for(u);
      static Fallback none;  // invalid = black
      render_fallback(fb ? *fb : none, elapsed(now, fallback_start_ms), out_frame);
      if (u == my_universe) dmx.set(out_frame);
      radio_frame(u, out_frame);
    }
  }
  dmx.service();

  // keep receivers fed when the laptop's frames are unchanged / slow (blackout: sends the black)
  if (mode != FALLBACK && elapsed(now, radio_last_ms) >= RADIO_KEEPALIVE_MS) {
    for (uint8_t u = 0; u < MAX_UNIVERSES; u++)
      if (u == my_universe || universe_active(u, now)) radio_frame(u, frames[u]);
  }

  // MIDI from the MIDI nodes -> USB, before anything slower: a drum hit shouldn't wait
  while (midi_tail != midi_head) {
    uint8_t p[6 + MIDI_MAX];
    uint8_t n;
    portENTER_CRITICAL(&beat_mux);
    const MidiIn& q = midi_queue[midi_tail];
    memcpy(p, q.mac, 6);
    n = q.len;
    memcpy(p + 6, q.data, n);
    midi_tail = (midi_tail + 1) % MIDI_QUEUE;
    portEXIT_CRITICAL(&beat_mux);
    usb_send(MSG_MIDI, p, 6 + n);
    if (Receiver* r = find_receiver(p)) {  // shown on the screen
      r->midi_count++;
      r->midi_ms = now ? now : 1;
      uint8_t hi = p[6] & 0xF0;
      bool note_off = hi == 0x80 || (hi == 0x90 && n >= 3 && p[8] == 0);
      if (!note_off) {
        memset(last_midi, 0, sizeof(last_midi));
        memcpy(last_midi, p + 6, n < 3 ? n : 3);
        last_midi_from = (int)(r - receivers);
      }
    }
  }

  // receiver heartbeats -> USB
  while (beat_tail != beat_head) {
    Heartbeat hb;
    portENTER_CRITICAL(&beat_mux);
    hb = beat_queue[beat_tail];
    beat_tail = (beat_tail + 1) % BEAT_QUEUE;
    portEXIT_CRITICAL(&beat_mux);
    Receiver* r = find_receiver(hb.mac);
    if (!r && n_receivers < MAX_RECEIVERS) {
      r = &receivers[n_receivers++];
      memcpy(r->mac, hb.mac, 6);
      r->announced = false;
      r->midi_count = 0;
      r->midi_ms = 0;
    }
    bool announce = r && !r->announced;
    if (r) {
      r->last_seen_ms = now;
      r->announced = true;
      r->type = hb.node_type;
      memcpy(r->name, hb.name, NAME_LEN);
      r->rssi = hb.rssi;
      r->loss_pct = hb.loss_pct;
    }
    usb_send(announce ? MSG_ANNOUNCE : MSG_HEARTBEAT, &hb, sizeof(hb));
  }

  // own heartbeat + status every second
  if ((int32_t)(now - next_beat_ms) >= 0) {
    next_beat_ms = now + HEARTBEAT_MS;
    uint32_t span = now - rate_window_start;
    frame_rate_x10 = span ? (uint16_t)min<uint32_t>(rate_count * 10000 / span, 65535) : 0;
    rate_count = 0;
    rate_window_start = now;
    send_own_beat(false);
    send_status();
  }
  show_status(now);
}
