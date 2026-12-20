// Gig fixes 19/12/2026 G3: why the board last restarted, as a word for the USB log ("reset reason: BROWNOUT").
// A BROWNOUT means the USB supply sagged (a weak port or hub): the app warns about it.
#pragma once

#include <esp_idf_version.h>
#include <esp_system.h>

static inline const char* reset_reason_name() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "POWERON";
    case ESP_RST_EXT: return "EXT";
    case ESP_RST_SW: return "SW";
    case ESP_RST_PANIC: return "PANIC";
    case ESP_RST_INT_WDT: return "INT_WDT";
    case ESP_RST_TASK_WDT: return "TASK_WDT";
    case ESP_RST_WDT: return "WDT";
    case ESP_RST_DEEPSLEEP: return "DEEPSLEEP";
    case ESP_RST_BROWNOUT: return "BROWNOUT";
    case ESP_RST_SDIO: return "SDIO";
#if ESP_IDF_VERSION_MAJOR >= 5
    case ESP_RST_USB: return "USB";
    case ESP_RST_JTAG: return "JTAG";
#endif
    default: return "UNKNOWN";
  }
}
