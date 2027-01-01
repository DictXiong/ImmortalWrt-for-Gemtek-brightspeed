// SPDX-License-Identifier: GPL-2.0-only
#include "gateway.h"
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <uci.h>

const struct driver *const drivers[] = {
    &bthome, &mibeacon, &qingping, &govee, &thermopro, &lywsd03mmc, NULL};
void identity(const byte *addr, char *id) {
    snprintf(id, 24, "%02x%02x%02x%02x%02x%02x_%c", addr[5], addr[4], addr[3], addr[2], addr[1],
             addr[0], addr[6] ? 'r' : 'p');
}

static struct uci_context *ctx;
static bool invalid;
static const char *option(struct uci_section *s, const char *name, const char *fallback) {
    struct uci_option *o = uci_lookup_option(ctx, s, name);
    if (!o)
        return fallback;
    if (o->type != UCI_TYPE_STRING) {
        invalid = true;
        return fallback;
    }
    return o->v.string;
}
static int number(struct uci_section *s, const char *name, const char *fallback, int lo, int hi) {
    const char *val = option(s, name, fallback);
    char *end;
    long n = strtol(val, &end, 10);
    if (end == val || *end || n < lo || n > hi) {
        invalid = true;
        return lo;
    }
    return n;
}
static bool topic(const char *p) {
    size_t n = strlen(p);
    if (!n || n > 96 || *p == '/' || p[n - 1] == '/' || strstr(p, "//"))
        return false;
    for (; *p; p++)
        if (!isalnum((unsigned char)*p) && !strchr("-_./", *p))
            return false;
    return true;
}

static bool parse_device(struct device *d, struct uci_section *s) {
    const char *mac = option(s, "address", ""), *type = option(s, "address_type", "public");
    const char *driver = option(s, "driver", "");
    if (strlen(mac) != 17 || (strcmp(type, "public") && strcmp(type, "random")))
        return false;
    for (int i = 0; i < 6; i++) {
        if (i)
            mac += 3;
        if (!isxdigit((unsigned char)mac[0]) || !isxdigit((unsigned char)mac[1]) ||
            (i < 5 && mac[2] != ':'))
            return false;
        d->address[5 - i] = strtoul(mac, NULL, 16);
    }
    d->address[6] = !strcmp(type, "random");
    for (int i = 0; drivers[i]; i++)
        if (!strcmp(driver, drivers[i]->id))
            d->driver = drivers[i];
    d->key_file = number(s, "bindkey_file", d->driver == &mibeacon ? "1" : "0", 0, 1);
    if (d->driver != &bthome && d->key_file != (d->driver == &mibeacon))
        return false;
    d->interval = number(s, "interval", "300", 60, 86400);
    d->name = option(s, "name", d->driver ? d->driver->model : "");
    return d->driver && *d->name && strlen(d->name) <= 64;
}

// The context owns all option strings for the lifetime of this process.
int configure(struct broker *b, struct device *devices) {
    ctx = uci_alloc_context();
    if (!ctx)
        return -1;
#ifdef TEST_PTY
    uci_set_confdir(ctx, ".");
#endif
    struct uci_package *p;
    if (uci_load(ctx, "ble_gateway", &p))
        return -1;
    struct uci_section *main = uci_lookup_section(ctx, p, "main");
    if (!main || strcmp(main->type, "gateway"))
        return -1;
    if (!number(main, "enabled", "0", 0, 1))
        return invalid ? -1 : 0;
    b->host = option(main, "host", "");
    b->topic = option(main, "topic", "ble");
    b->username = option(main, "username", "");
    b->tls = number(main, "tls", "1", 0, 1);
    b->ca_file = number(main, "ca_file", "0", 0, 1);
    b->password = number(main, "password_file", "0", 0, 1);
    b->port = number(main, "port", b->tls ? "8883" : "1883", 1, 65535);
    bool discovery = number(main, "discovery", "0", 0, 1);
    b->discovery = discovery ? option(main, "discovery_prefix", "homeassistant") : "";
    if (strlen(b->host) > 253 || strpbrk(b->host, " \r\n\t/@") || strlen(b->username) > 128 ||
        !topic(b->topic) || (b->password && !*b->username) ||
        (b->ca_file && (!b->tls || !*b->host)) ||
        (discovery && (!*b->host || !topic(b->discovery))))
        return -1;
    int n = 0;
    struct uci_element *e;
    uci_foreach_element(&p->sections, e) {
        struct uci_section *s = uci_to_section(e);
        if (strcmp(s->type, "device") || !number(s, "enabled", "1", 0, 1))
            continue;
        if (n == MAX_DEVICES || !parse_device(devices + n, s))
            return -1;
        for (int i = 0; i < n; i++)
            if (!memcmp(devices[i].address, devices[n].address, 7))
                return -1;
        n++;
    }
    return invalid || !n ? -1 : n;
}
