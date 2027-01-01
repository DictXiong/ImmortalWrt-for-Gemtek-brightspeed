// SPDX-License-Identifier: GPL-2.0-only
#include "gateway.h"
#include <stdio.h>

// MiBeacon product 0x055b. No decryption or bind key is needed for GATT.
static bool matches(struct advertisement *report) {
    const byte *ad = report->data;
    if (report->len < 8 || ad[0] != 0x16 || u16(ad + 1) != 0xfe95 || u16(ad + 5) != 0x055b)
        return false;
    int version = ad[4] >> 4;
    return version >= 2 && version <= 5;
}

static const char *read_sample(int fd, json_object *sample) {
    static const byte service[] = {0xa6, 0xa3, 0x7d, 0x99, 0xf2, 0x6f, 0x1a, 0x8a,
                                   0x0c, 0x4b, 0x0a, 0x7a, 0xb0, 0xcc, 0xe0, 0xeb};
    static const byte characteristic[] = {0xa6, 0xa3, 0x7d, 0x99, 0xf2, 0x6f, 0x1a, 0x8a,
                                          0x0c, 0x4b, 0x0a, 0x7a, 0xc1, 0xcc, 0xe0, 0xeb};
    byte value[5];
    const char *err = gatt_notify(fd, service, characteristic, value, sizeof(value));
    if (err)
        return err;
    int t = (int16_t)u16(value), rh = value[2], mv = u16(value + 3);
    if (t < -5000 || t > 8000 || rh > 100 || mv < 1000 || mv > 4000)
        return "invalid_reading";
    char exact[16];
    snprintf(exact, sizeof(exact), "%.2f", t / 100.0);
    json_object_object_add(sample, "temperature", json_object_new_double_s(t / 100.0, exact));
    putnum(sample, "humidity", rh);
    putnum(sample, "battery_mv", mv);
    return NULL;
}
static const struct field fields[] = {{"temperature", "Temperature", "°C", "temperature"},
                                      {"humidity", "Humidity", "%", "humidity"},
                                      {"battery_mv", "Battery voltage", "mV", "voltage"},
                                      {0}};
const struct driver lywsd03mmc = {"lywsd03mmc", "LYWSD03MMC", "Xiaomi", matches,
                                  read_sample,  fields,       NULL};
