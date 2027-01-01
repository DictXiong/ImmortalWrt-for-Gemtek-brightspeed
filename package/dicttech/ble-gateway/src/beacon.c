// SPDX-License-Identifier: GPL-2.0-only
// Passive Service Data (AD type 0x16). No connection requests, including on key errors.
#include "gateway.h"
#include <fcntl.h>
#include <math.h>
#include <openssl/evp.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static uint32_t u24(const byte *p) { return u16(p) | (uint32_t)p[2] << 16; }
static uint32_t u32(const byte *p) { return u24(p) | (uint32_t)p[3] << 24; }

static bool read_key(struct device *d) {
    char id[24], path[80], text[34];
    identity(d->address, id);
#ifdef TEST_PTY
    snprintf(path, sizeof(path), "./ble-gateway.%s.key", id);
#else
    snprintf(path, sizeof(path), "/etc/ble-gateway.%s.key", id);
#endif
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0)
        return false;
    struct stat st;
    bool ok = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == geteuid() &&
              (st.st_mode & 0777) == 0600 && (st.st_size == 32 || st.st_size == 33);
    ssize_t n = ok ? read(fd, text, sizeof(text)) : -1;
    close(fd);
    ok = ok && n == st.st_size && (n == 32 || text[32] == '\n');
    for (int i = 0; ok && i < 32; i++) {
        int v = OPENSSL_hexchar2int(text[i]);
        ok = v >= 0;
        if (ok)
            d->key[i / 2] = i % 2 ? d->key[i / 2] | v : v << 4;
    }
    OPENSSL_cleanse(text, sizeof(text));
    return ok;
}

// Both protocols use a four-byte CCM tag. Only authenticated plaintext reaches a parser.
static bool authenticate(const byte *key, const byte *nonce, int ivlen, const byte *src, int len,
                         const byte *tag, byte *out, bool mi) {
    EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();
    const byte aad = 0x11;
    int n;
    bool ok = ctx && EVP_DecryptInit_ex(ctx, EVP_aes_128_ccm(), NULL, NULL, NULL) == 1 &&
              EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_CCM_SET_IVLEN, ivlen, NULL) == 1 &&
              EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_CCM_SET_TAG, 4, (void *)tag) == 1 &&
              EVP_DecryptInit_ex(ctx, NULL, NULL, key, nonce) == 1 &&
              EVP_DecryptUpdate(ctx, NULL, &n, NULL, len) == 1 &&
              (!mi || EVP_DecryptUpdate(ctx, NULL, &n, &aad, 1) == 1) &&
              EVP_DecryptUpdate(ctx, out, &n, src, len) == 1 && n == len;
    EVP_CIPHER_CTX_free(ctx);
    return ok;
}

bool reading(json_object *o, const char *field, double value) {
    if (!isfinite(value) || json_object_object_get(o, field))
        return false;
    if ((!strcmp(field, "humidity") || !strcmp(field, "battery")) && (value < 0 || value > 100))
        return false;
    if (!strcmp(field, "temperature") || !strcmp(field, "temperature_aux")) {
        if (value < -273.15 || value > 1000)
            return false;
    }
    if (!strcmp(field, "battery") || !strcmp(field, "battery_mv") || !strcmp(field, "battery_low"))
        putnum(o, field, value);
    else {
        char text[32];
        snprintf(text, sizeof(text), "%.2f", value);
        json_object_object_add(o, field, json_object_new_double_s(value, text));
    }
    return true;
}

// Only commit a complete frame. Unknown BTHome types have no length prefix.
static bool bt_objects(json_object *o, const byte *p, int len, int *packet_id) {
    while (len) {
        int id = *p++, n;
        len--;
        const char *field;
        double scale = 1;
        bool sign = false;
        switch (id) {
        case 0x00:
            if (!len || *packet_id >= 0)
                return false;
            *packet_id = *p++;
            len--;
            continue;
        case 0x01:
            field = "battery";
            n = 1;
            break;
        case 0x02:
        case 0x45:
            field = json_object_object_get(o, "temperature") ? "temperature_aux" : "temperature";
            sign = true;
            n = 2;
            scale = id == 2 ? 100 : 10;
            break;
        case 0x03:
            field = "humidity";
            n = 2;
            scale = 100;
            break;
        case 0x57:
        case 0x58:
            if (!len || !reading(o,
                                 json_object_object_get(o, "temperature") ? "temperature_aux"
                                                                          : "temperature",
                                 (int8_t)*p * (id == 0x57 ? 1.0 : 0.35)))
                return false;
            len--;
            p++;
            continue;
        case 0x2e:
            field = "humidity";
            n = 1;
            break;
        case 0x04:
            field = "pressure";
            n = 3;
            scale = 100;
            break;
        case 0x05:
            field = "illuminance";
            n = 3;
            scale = 100;
            break;
        case 0x0c:
            field = "battery_mv";
            n = 2;
            break;
        case 0x4a:
            field = "battery_mv";
            n = 2;
            scale = 0.01;
            break;
        case 0x15:
            if (!len || *p > 1)
                return false;
            field = "battery_low";
            n = 1;
            break;
        case 0x10:
        case 0x11:
        case 0x0f: // optional PVVX switch, opening, binary inputs
            if (!len || *p > 1)
                return false;
            p++;
            len--;
            continue;
        default:
            return false;
        }
        if (len < n)
            return false;
        int raw = n == 1 ? p[0] : n == 2 ? (int)u16(p) : (int)u24(p);
        if (!reading(o, field, (sign ? (int16_t)raw : raw) / scale))
            return false;
        len -= n;
        p += n;
    }
    return json_object_object_length(o) != 0;
}

static bool mi_objects(json_object *o, const byte *p, int len) {
    while (len) {
        if (len < 3 || len < 3 + p[2])
            return false;
        int type = u16(p), n = p[2];
        p += 3;
        switch (type) {
        case 0x1004:
            if (n != 2 || !reading(o, "temperature", (int16_t)u16(p) / 10.0))
                return false;
            break;
        case 0x1006:
            if (n != 2 || !reading(o, "humidity", u16(p) / 10.0))
                return false;
            break;
        case 0x100d:
            if (n != 4 || !reading(o, "temperature", (int16_t)u16(p) / 10.0) ||
                !reading(o, "humidity", u16(p + 2) / 10.0))
                return false;
            break;
        case 0x100a:
        case 0x4803:
        case 0x4c03:
            if ((n != 1 && !(type == 0x100a && n == 3)) || !reading(o, "battery", p[0]))
                return false;
            if (n == 3 && !reading(o, "battery_mv", u16(p + 1)))
                return false;
            break;
        case 0x4801:
        case 0x4c01: {
            if (n != 4)
                return false;
            float v;
            uint32_t bits = u32(p);
            memcpy(&v, &bits, sizeof(v));
            if (!reading(o, "temperature", v))
                return false;
            break;
        }
        case 0x4802:
        case 0x4c02:
            if (n != 1 || !reading(o, "humidity", p[0]))
                return false;
            break;
        default:
            break; // unknown length-delimited MiBeacon object
        }
        p += n;
        len -= n + 3;
    }
    return json_object_object_length(o) != 0;
}

static bool bt_matches(struct advertisement *report) {
    const byte *ad = report->data;
    if (report->len < 6 || ad[0] != 0x16 || u16(ad + 1) != 0xfcd2 || (ad[3] & 0xf8) != 0x40)
        return false;
    report->encrypted = ad[3] & 1;
    return true;
}
static bool mi_matches(struct advertisement *report) {
    const byte *ad = report->data;
    if (report->len < 8 || ad[0] != 0x16 || u16(ad + 1) != 0xfe95 || (ad[3] & 0x80) ||
        (ad[4] >> 4 != 4 && ad[4] >> 4 != 5))
        return false;
    switch (u16(ad + 5)) {
    case 0x055b:
        report->model = "LYWSD03MMC";
        break;
    case 0x16e4:
    case 0x2542:
        report->model = "LYWSD02MMC";
        break;
    case 0x55b5:
    case 0x5bea:
        report->model = "MJWSD06MMC";
        break;
    default:
        return false;
    }
    report->encrypted = ad[3] & 8;
    return true;
}

static const struct field fields[] = {
    {"temperature", "Temperature", "°C", "temperature"},
    {"humidity", "Humidity", "%", "humidity"},
    {"battery", "Battery", "%", "battery"},
    {"battery_mv", "Battery voltage", "mV", "voltage"},
    {"pressure", "Pressure", "hPa", "atmospheric_pressure"},
    {"illuminance", "Illuminance", "lx", "illuminance"},
    {"temperature_aux", "Auxiliary temperature", "°C", "temperature"},
    {"battery_low", "Low battery", NULL, "battery"},
    {0}};

static const char *decode(struct device *d, const byte *ad, int len, json_object *o) {
    const bool mi = d->driver == &mibeacon;
    const byte *p = ad + (mi ? 8 : 4), *end = ad + len;
    bool encrypted = ad[3] & (mi ? 8 : 1);
    if (encrypted)
        d->encrypted++;
    if (ad[3] & (mi ? 16 : 2)) {
        if (end - p < 6 || memcmp(p, d->address, 6))
            return "address";
        p += 6;
    }
    if (mi) {
        if (!(ad[3] & 0x40))
            return "no_objects";
        if (ad[3] & 0x20) {
            if (p == end)
                return "format";
            if (*p++ & 0x20) {
                if (p == end)
                    return "format";
                p++;
            }
        }
    }
    if (encrypted != d->key_file)
        return encrypted ? "key_required" : "plaintext_rejected";
    byte clear[255];
    uint32_t counter = 0;
    if (encrypted) {
        int tail = mi ? 7 : 8;
        if (end - p <= tail)
            return "format";
        end -= tail;
        if (!d->key_loaded) {
            if (d->key_checked)
                return "key_file";
            d->key_checked = true;
            d->key_loaded = read_key(d);
            if (!d->key_loaded)
                return "key_file";
        }
        byte nonce[13];
        if (mi) {
            memcpy(nonce, d->address, 6);
            memcpy(nonce + 6, ad + 5, 3);
            memcpy(nonce + 9, end, 3);
            counter = ad[7] | (u24(end) << 8);
        } else {
            for (int i = 0; i < 6; i++)
                nonce[i] = d->address[5 - i];
            memcpy(nonce + 6, ad + 1, 3);
            memcpy(nonce + 9, end, 4);
            counter = u32(end);
        }
        if (!authenticate(d->key, nonce, mi ? 12 : 13, p, end - p, ad + len - 4, clear, mi))
            return "authentication";
        if (d->have_counter && counter <= d->counter)
            return "duplicate";
        len = end - p;
        p = clear;
    } else {
        len = end - p;
    }
    int packet_id = -1;
    if (!(mi ? mi_objects(o, p, len) : bt_objects(o, p, len, &packet_id)))
        return "unsupported_data";
    if (encrypted) {
        d->have_counter = true;
        d->counter = counter;
    } else if (packet_id >= 0) {
        if (d->have_counter && d->counter == (uint32_t)packet_id)
            return "duplicate";
        d->have_counter = true;
        d->counter = packet_id;
    }
    return NULL;
}

const struct driver bthome = {"bthome", "BTHome v2", "BTHome", bt_matches, NULL, fields, decode};
const struct driver mibeacon = {
    "mibeacon", "Xiaomi MiBeacon", "Xiaomi", mi_matches, NULL, fields, decode};
