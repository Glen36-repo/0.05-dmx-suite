// Wired DMX output on the Unit DMX (U183). A changed frame goes out as soon as the previous packet
// has left the wire (no waiting for the 40 Hz tick); unchanged frames are refreshed every
// DMX_REFRESH_MS.
//
// Plain UART, no DMX library: 250 kbaud 8N2, with the break made by sending one 0x00 at
// DMX_BREAK_BAUD (config.h). One 0x00 is 9 bits low (start + 8 data) then 2 stop bits high, so
// break = 9 / baud and mark after break = 2 / baud: 40 kbaud gives 225 us break, 50 us MAB.
// Firmware up to 0.4.0 used 80 kbaud (112 us / 25 us): inside DMX512-A, but an LCB803 bar
// flipped DMX <-> slave on it and BeamZ SlimPar 35s never locked, while both held steady on the
// Open DMX interface (483 us break) (05/12/2026).
// The esp_dmx driver used before produced a signal the bar saw as DMX but could not read. The
// Unit DMX switches direction by itself: there is no enable pin. Its 120 ohm switch matters and
// is not settled: one unit lit the bar with it off, another only with it on (see firmware/README.md).
#pragma once

#include <Arduino.h>
#include <driver/uart.h>

#include "config.h"
#include "proto.h"

class DmxOut {
 public:
  static constexpr size_t PACKET = 1 + proto::DMX_CHANNELS;  // start code + 512 slots
  // 513 slots x 44 us, plus break, MAB and margin
  static constexpr uint32_t PACKET_US = 22600 + 11000000UL / DMX_BREAK_BAUD + 500;

  bool begin() {
    uart_.setTxBufferSize(1024);  // a whole packet: write() returns at once and the driver feeds the UART
    uart_.begin(250000, SERIAL_8N2, DMX_RX_PIN, DMX_TX_PIN);
    ok_ = (bool)uart_;
    return ok_;
  }

  void set(const uint8_t* channels /*512*/) {
    memcpy(pkt_ + 1, channels, proto::DMX_CHANNELS);
    dirty_ = true;
    service();  // try to send right now
  }

  void service() {
    if (!ok_) return;
    uint32_t now = micros();
    uint32_t since = now - last_us_;
    if (started_ && since < PACKET_US) return;                    // previous packet still on the wire
    if (!dirty_ && started_ && since < DMX_REFRESH_MS * 1000UL) return;
    // ...and the UART agrees it has gone (but never wait on that for more than two packet times)
    if (uart_wait_tx_done(UART_NUM_1, 0) != ESP_OK && since < 2 * PACKET_US) return;
    uart_.updateBaudRate(DMX_BREAK_BAUD);
    uart_.write((uint8_t)0);  // break + mark after break
    uart_.flush();            // 11 bit times at the break baud (275 us at 40 kbaud)
    uart_.updateBaudRate(250000);
    uart_.write(pkt_, PACKET);  // into the TX buffer: does not block
    dirty_ = false;
    started_ = true;
    last_us_ = micros();
    packets++;
  }

  const uint8_t* channels() const { return pkt_ + 1; }
  bool ok() const { return ok_; }
  uint32_t packets = 0;

 private:
  HardwareSerial uart_{1};
  uint8_t pkt_[PACKET] = {0};  // slot 0 = start code 0
  bool dirty_ = false;
  bool ok_ = false;
  bool started_ = false;
  uint32_t last_us_ = 0;
};
