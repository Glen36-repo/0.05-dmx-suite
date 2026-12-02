// 0.05 MIDI node: AtomS3 Lite + Unit MIDI (U187).
// DIN IN -> ESP-NOW: the node passes it to the laptop over USB (MSG_MIDI), and every other MIDI node
// plays it out of its DIN OUT (pedal board -> HX Stomp with no laptop in between).
// Each radio packet holds whole MIDI messages and goes out MIDI_REPEATS times (broadcasts aren't
// acknowledged); listeners drop the repeats by sequence number.
// Sends a heartbeat every second (node type MIDI), takes a name (ASSIGN) and identify, and follows
// the node's radio channel like a receiver does.
// LED: green = linked to the rig, blue = linked but unnamed, red = nothing heard from the rig,
// cyan flash = MIDI in or out, white flashing = identify, purple blinking = looking for the rig on
// every radio channel.
// Button: sends a test note (channel 16, note 127) so the link can be checked with no MIDI gear.
// USB serial (115200): one line per message, for the bench.
// Protocol: docs/PROTOCOL.md A4.

#include <Arduino.h>
#include <Preferences.h>
#include <driver/gpio.h>

#include "config.h"
#include "proto.h"
#include "radio.h"

using namespace proto;

static HardwareSerial midi_uart(1);
static Preferences prefs;
static radio::MidiStream stream;
static radio::MidiDedupe dedupe;  // Wi-Fi task only

static uint8_t my_mac[6];
static char my_name[NAME_LEN] = {0};
static uint32_t net_id;
static uint32_t boot_ms;

// shared with the Wi-Fi task
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static uint8_t out_ring[256];  // radio -> DIN OUT; uint8_t indexes wrap by themselves
static volatile uint8_t out_head = 0, out_tail = 0;
static uint8_t node_mac[6];
static volatile bool have_node = false;
static volatile int8_t last_rssi = RSSI_NA;
static volatile bool assign_pending = false;
static char assign_name[NAME_LEN];
static volatile uint32_t identify_until_ms = 0;
static volatile uint32_t activity_until_ms = 0;

static uint8_t tx_seq;
static uint32_t last_midi_ms = 0;
static bool have_midi = false;
static uint32_t next_beat_ms = 0;

static uint8_t channel = RADIO_CHANNEL;
static volatile uint8_t move_to = 0;
static volatile uint32_t last_valid_ms = 0;
static uint32_t scan_next_ms = 0;
static bool scanning = false;

static void on_promisc(void* buf, wifi_promiscuous_pkt_type_t type) {
  if (type != WIFI_PKT_MGMT || !have_node) return;
  const wifi_promiscuous_pkt_t* pkt = (const wifi_promiscuous_pkt_t*)buf;
  if (!memcmp(pkt->payload + 10, node_mac, 6)) last_rssi = pkt->rx_ctrl.rssi;
}

static void on_radio(const uint8_t* mac, const uint8_t* data, int len) {
  if (!radio::valid(data, len, net_id)) return;
  const radio::Header* h = (const radio::Header*)data;
  uint32_t now = millis();
  last_valid_ms = now ? now : 1;
  switch (h->kind) {
    case radio::SET_CHANNEL: {
      if (len != (int)sizeof(radio::SetChannel)) return;
      uint8_t ch = ((const radio::SetChannel*)data)->channel;
      if (radio_link::valid_channel(ch)) move_to = ch;
      return;
    }
    case radio::DMX_CHUNK:  // only the node sends these: that's whose signal strength we report
      portENTER_CRITICAL(&mux);
      memcpy(node_mac, mac, 6);
      have_node = true;
      portEXIT_CRITICAL(&mux);
      return;
    case radio::ASSIGN: {
      if (len != (int)sizeof(radio::Assign)) return;
      const radio::Assign* a = (const radio::Assign*)data;
      if (memcmp(a->mac, my_mac, 6)) return;
      portENTER_CRITICAL(&mux);
      memcpy(assign_name, a->name, NAME_LEN);
      assign_pending = true;  // flash write happens in loop()
      portEXIT_CRITICAL(&mux);
      return;
    }
    case radio::IDENTIFY: {
      if (len != (int)sizeof(radio::Identify)) return;
      const radio::Identify* m = (const radio::Identify*)data;
      if (!memcmp(m->mac, my_mac, 6)) identify_until_ms = now + m->seconds * 1000UL;
      return;
    }
    case radio::MIDI_MSG: {  // another MIDI node heard something: out of our DIN OUT
      if (!MIDI_OUT) return;
      const int head = (int)offsetof(radio::MidiMsg, data);
      if (len < head) return;
      const radio::MidiMsg* m = (const radio::MidiMsg*)data;
      if (!m->len || m->len > MIDI_MAX || len < head + m->len) return;
      if (!dedupe.fresh(mac, m->seq)) return;
      portENTER_CRITICAL(&mux);
      for (uint8_t i = 0; i < m->len; i++) {
        uint8_t next = out_head + 1;
        if (next == out_tail) break;  // full: drop the rest
        out_ring[out_head] = m->data[i];
        out_head = next;
      }
      portEXIT_CRITICAL(&mux);
      activity_until_ms = now + 80;
      return;
    }
  }
}

static void led(uint8_t r, uint8_t g, uint8_t b) {
  static uint32_t last = 0xFFFFFFFF;
  uint32_t rgb = ((uint32_t)r << 16) | ((uint32_t)g << 8) | b;
  if (rgb == last) return;
  last = rgb;
  neopixelWrite(STATUS_LED_PIN, r, g, b);
}

static void update_led(uint32_t now, bool linked) {
  if ((int32_t)(identify_until_ms - now) > 0) {
    bool on = (now / 150) % 2;
    led(on * 60, on * 60, on * 60);
  } else if (scanning) {
    bool on = (now / 300) % 2;
    led(on * 30, 0, on * 40);
  } else if ((int32_t)(activity_until_ms - now) > 0) {
    led(0, 50, 50);
  } else if (!linked) {
    led(40, 0, 0);
  } else if (!my_name[0]) {
    led(0, 0, 40);
  } else {
    led(0, 30, 0);
  }
}

static void log_bytes(const char* what, const uint8_t* d, uint8_t n) {
  if (!Serial) return;  // nobody listening on USB
  Serial.print(what);
  for (uint8_t i = 0; i < n; i++) Serial.printf(" %02X", d[i]);
  Serial.println();
}

// Whole MIDI messages -> the air.
static void send_midi(const uint8_t* d, uint8_t n, uint32_t now) {
  radio::MidiMsg m;
  radio::header(m.h, radio::MIDI_MSG, net_id);
  m.seq = tx_seq++;
  m.len = n;
  memcpy(m.data, d, n);
  for (uint8_t i = 0; i < radio::MIDI_REPEATS; i++) radio_link::send(&m, offsetof(radio::MidiMsg, data) + n);
  last_midi_ms = now;
  have_midi = true;
  activity_until_ms = now + 80;
  log_bytes("in ", d, n);
}

static void send_beat(uint32_t now) {
  radio::Beat b = {};
  radio::header(b.h, radio::HEARTBEAT, net_id);
  Heartbeat& hb = b.hb;
  memcpy(hb.mac, my_mac, 6);
  hb.node_type = MIDI;
  hb.fw[0] = FW_MAJOR; hb.fw[1] = FW_MINOR; hb.fw[2] = FW_PATCH;
  hb.uptime_s = (now - boot_ms) / 1000;
  hb.rssi = have_node ? last_rssi : RSSI_NA;
  hb.loss_pct = LOSS_NA;
  hb.last_data_age_ms = have_midi ? elapsed(now, last_midi_ms) : AGE_NEVER;
  hb.universe = UNIVERSE_NONE;
  memcpy(hb.name, my_name, NAME_LEN);
  radio_link::send(&b, sizeof(b));
}

void setup() {
  boot_ms = millis();
  neopixelWrite(STATUS_LED_PIN, 20, 20, 0);  // yellow: booting
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  Serial.setTxTimeoutMs(0);  // never wait on a USB port nobody is reading
  Serial.begin(115200);
  prefs.begin("midi", true);
  prefs.getBytes("name", my_name, NAME_LEN);
  channel = prefs.getUChar("channel", RADIO_CHANNEL);
  if (!radio_link::valid_channel(channel)) channel = RADIO_CHANNEL;
  prefs.end();
  net_id = radio_link::net_id();
  radio_link::begin(on_radio, channel);
  radio_link::own_mac(my_mac);
  esp_wifi_set_promiscuous(true);
  esp_wifi_set_promiscuous_rx_cb(on_promisc);
  tx_seq = (uint8_t)esp_random();  // so the first packet after a restart isn't taken for a repeat
  stream.keep_clock = MIDI_SEND_CLOCK;
  midi_uart.begin(31250, SERIAL_8N1, MIDI_RX_PIN, MIDI_TX_PIN);
  gpio_pullup_en((gpio_num_t)MIDI_RX_PIN);  // idle high with no unit plugged in: no phantom bytes
}

void loop() {
  uint32_t now = millis();

  // DIN IN -> radio. Messages that arrive together share a packet.
  uint8_t batch[MIDI_MAX], batch_len = 0, msg[3];
  int n = midi_uart.available();
  while (n-- > 0) {
    uint8_t got = stream.push(midi_uart.read(), msg);
    if (!got) continue;
    if (batch_len + got > MIDI_MAX) {
      send_midi(batch, batch_len, now);
      batch_len = 0;
    }
    memcpy(batch + batch_len, msg, got);
    batch_len += got;
  }
  if (batch_len) send_midi(batch, batch_len, now);

  // button: a test note, so the link can be checked without MIDI gear
  static bool was_down = false;
  static uint32_t button_ms = 0;
  bool down = digitalRead(BUTTON_PIN) == LOW;
  if (down != was_down && elapsed(now, button_ms) > 30) {
    was_down = down;
    button_ms = now;
    const uint8_t on[3] = {0x9F, 127, 100}, off[3] = {0x8F, 127, 0};
    send_midi(down ? on : off, 3, now);
  }

  // radio -> DIN OUT
  uint8_t out[64], out_n = 0;
  portENTER_CRITICAL(&mux);
  while (out_tail != out_head && out_n < sizeof(out)) out[out_n++] = out_ring[out_tail++];
  portEXIT_CRITICAL(&mux);
  if (out_n) {
    midi_uart.write(out, out_n);
    log_bytes("out", out, out_n);
  }

  // the node moved channel: follow it, and remember
  if (move_to) {
    channel = move_to;
    move_to = 0;
    radio_link::set_channel(channel);
    prefs.begin("midi", false);
    prefs.putUChar("channel", channel);
    prefs.end();
    last_valid_ms = now;
  }

  // nothing from the rig for a while: look on every channel
  uint32_t quiet = elapsed(now, last_valid_ms ? last_valid_ms : boot_ms);
  if (!scanning && quiet > SCAN_AFTER_MS) {
    scanning = true;
    scan_next_ms = now;
  }
  if (scanning) {
    if (last_valid_ms && elapsed(now, last_valid_ms) < SCAN_DWELL_MS) {
      scanning = false;
      prefs.begin("midi", false);
      prefs.putUChar("channel", channel);
      prefs.end();
    } else if ((int32_t)(now - scan_next_ms) >= 0) {
      channel = channel >= MAX_CHANNEL ? MIN_CHANNEL : channel + 1;
      radio_link::set_channel(channel);
      scan_next_ms = now + SCAN_DWELL_MS;
    }
  }

  if (assign_pending) {
    portENTER_CRITICAL(&mux);
    memcpy(my_name, assign_name, NAME_LEN);
    assign_pending = false;
    portEXIT_CRITICAL(&mux);
    prefs.begin("midi", false);
    prefs.putBytes("name", my_name, NAME_LEN);
    prefs.end();
  }

  if ((int32_t)(now - next_beat_ms) >= 0) {
    next_beat_ms = now + HEARTBEAT_MS;
    send_beat(now);
  }
  bool linked = last_valid_ms && elapsed(now, last_valid_ms) < RECEIVER_SILENCE_MS;
  update_led(now, linked);
}
