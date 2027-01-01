// SPDX-License-Identifier: GPL-2.0-only
// Unencrypted environmental sensors. Names and UUIDs are matched per report.
#include "gateway.h"
#include <ctype.h>
#include <string.h>

static bool qp_matches(struct advertisement *report) {
    const byte *ad = report->data;
    if (report->len < 14 || ad[0] != 0x16 || u16(ad + 1) != 0xfdcd ||
        (ad[3] & ~0x82) != 0x08)
        return false;
    switch (ad[4]) {
    case 0x01:
    case 0x07:
    case 0x16:
        report->model = "CGG1";
        break;
    case 0x4f:
        report->model = "CGG3";
        break;
    case 0x0c:
        report->model = "CGD1";
        break;
    case 0x10:
        report->model = "CGDK2";
        break;
    case 0x09:
        report->model = "CGP1W";
        break;
    case 0x18:
    case 0x26:
        report->model = "CGP23W";
        break;
    case 0x33:
    case 0x5d:
        report->model = "CGP22C";
        break;
    case 0x0e:
    case 0x24:
        report->model = "CGDN1";
        break;
    default:
        return false;
    }
    return true;
}

static const char *qp_decode(struct device *d, const byte *ad, int len, json_object *o) {
    // Air Monitor Lite can embed a different interface address. CGDK2 may omit it.
    const byte *embedded = ad + 5;
    if (ad[4] != 0x0e && ad[4] != 0x24 && memcmp(embedded, d->address, 6) &&
        !(ad[4] == 0x10 && !memcmp(embedded, (byte[6]){0}, 6)))
        return "address";
    const byte *p = ad + 11, *end = ad + len;
    int packet = -1;
    while (p < end) {
        if (end - p < 2 || p[1] > end - p - 2)
            return "format";
        int tag = p[0], n = p[1];
        p += 2;
        switch (tag) {
        case 0x01:
            if (n != 4 || !reading(o, "temperature", (int16_t)u16(p) / 10.0) ||
                !reading(o, "humidity", u16(p + 2) / 10.0))
                return "invalid_reading";
            break;
        case 0x02:
            // 0xff indicates external power, with no measured percentage.
            if (n != 1 || (p[0] != 0xff && !reading(o, "battery", p[0])))
                return "invalid_reading";
            break;
        case 0x07:
            if (n != 2 || !reading(o, "pressure", u16(p) / 10.0))
                return "invalid_reading";
            break;
        case 0x09:
            if (n != 4 || !reading(o, "illuminance", u16(p) + 65536.0 * u16(p + 2)))
                return "invalid_reading";
            break;
        case 0x0f:
            if (n != 1 || packet >= 0)
                return "format";
            packet = *p;
            break;
        case 0x12:
            if (n != 4 || !reading(o, "pm25", u16(p)) || !reading(o, "pm10", u16(p + 2)))
                return "invalid_reading";
            break;
        case 0x13:
            if (n != 2 || !reading(o, "co2", u16(p)))
                return "invalid_reading";
            break;
        default:
            // Skip length-delimited extensions. 0x18 is a capability bitmap.
            break;
        }
        p += n;
    }
    if (!json_object_object_length(o))
        return "no_objects";
    if (packet >= 0) {
        if (d->have_counter && d->counter == (uint32_t)packet)
            return "duplicate";
        d->have_counter = true;
        d->counter = packet;
    }
    return NULL;
}

static bool hex_suffix(const byte *p) {
    return isxdigit(p[0]) && isxdigit(p[1]) && isxdigit(p[2]) && isxdigit(p[3]);
}

static bool govee_matches(struct advertisement *report) {
    const byte *ad = report->data;
    if (report->len != 9 || ad[0] != 0xff || report->name_len != 12 ||
        memcmp(report->name, "GVH", 3) || report->name[7] != '_' || !hex_suffix(report->name + 8))
        return false;
    bool service = false;
    for (int i = 0; i < report->uuid_len; i += 2)
        service |= u16(report->uuids + i) == 0xec88;
    if (!service)
        return false;
    if (u16(ad + 1) == 0x0001 && ad[3] == 1 && ad[4] == 1) {
        if (!memcmp(report->name + 3, "5102", 4))
            report->model = "H5102";
        else if (!memcmp(report->name + 3, "5100", 4))
            report->model = "H5100";
        else
            return false;
    } else if (u16(ad + 1) == 0xec88 && !ad[3] && !memcmp(report->name + 3, "5075", 4)) {
        report->model = "H5075";
    } else {
        return false;
    }
    return true;
}

static const char *govee_decode(struct device *d, const byte *ad, int len, json_object *o) {
    (void)d;
    (void)len;
    const byte *p = ad + (u16(ad + 1) == 0xec88 ? 4 : 5);
    // The sign bit applies to temperature only, in a shared 24-bit word.
    int raw = ((p[0] & 127) << 16) | (p[1] << 8) | p[2];
    double t = (raw / 1000) / (p[0] & 128 ? -10.0 : 10.0);
    if ((p[3] & 128) || t < -90 || t > 130 || !reading(o, "temperature", t) ||
        !reading(o, "humidity", (raw % 1000) / 10.0) || !reading(o, "battery", p[3]))
        return "invalid_reading";
    return NULL;
}

static bool tp_matches(struct advertisement *report) {
    const byte *ad = report->data;
    if (report->len != 7 || ad[0] != 0xff || ad[1] != 0xc2 || ad[6] != 0x2c ||
        report->name_len != 12 || memcmp(report->name + 5, " (", 2) || report->name[11] != ')' ||
        !hex_suffix(report->name + 7))
        return false;
    if (!memcmp(report->name, "TP357", 5))
        report->model = "TP357";
    else if (!memcmp(report->name, "TP359", 5))
        report->model = "TP359";
    else
        return false;
    return true;
}

static const char *tp_decode(struct device *d, const byte *ad, int len, json_object *o) {
    (void)d;
    (void)len;
    // ThermoPro stores part of the temperature in the company identifier.
    double t = (int16_t)u16(ad + 2) / 10.0;
    int battery = ad[5] & 3;
    if (t < -90 || t > 130 || !reading(o, "temperature", t) || !reading(o, "humidity", ad[4]))
        return "invalid_reading";
    if (battery != 3)
        reading(o, "battery", battery ? battery * 50 : 1);
    return NULL;
}

static const struct field fields[] = {
    {"temperature", "Temperature", "°C", "temperature"},
    {"humidity", "Humidity", "%", "humidity"},
    {"battery", "Battery", "%", "battery"},
    {0}};
static const struct field qp_fields[] = {
    {"temperature", "Temperature", "°C", "temperature"},
    {"humidity", "Humidity", "%", "humidity"},
    {"battery", "Battery", "%", "battery"},
    {"pressure", "Pressure", "hPa", "atmospheric_pressure"},
    {"illuminance", "Illuminance", "lx", "illuminance"},
    {"co2", "Carbon dioxide", "ppm", "carbon_dioxide"},
    {"pm25", "PM2.5", "µg/m³", "pm25"},
    {"pm10", "PM10", "µg/m³", "pm10"},
    {0}};
const struct driver qingping = {"qingping", "Qingping", "Qingping", qp_matches, NULL, qp_fields, qp_decode};
const struct driver govee = {"govee", "Govee", "Govee", govee_matches, NULL, fields, govee_decode};
const struct driver thermopro = {"thermopro", "ThermoPro", "ThermoPro", tp_matches, NULL, fields, tp_decode};
