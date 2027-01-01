// SPDX-License-Identifier: GPL-2.0-only
#pragma once
#include <json-c/json.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <time.h>

#ifdef TEST_PTY
#define RUN "."
#define PASSWORD "./mqtt.password"
#define MQTT_CA "./mqtt.ca.crt"
#else
#define RUN "/var/run/ble-gateway"
#define PASSWORD "/etc/ble-gateway.password"
#define MQTT_CA "/etc/ble-gateway.ca.crt"
#endif
#define MAX_DEVICES 32
#define DISCOVERY_TTL 120
typedef uint8_t byte;
extern volatile sig_atomic_t stopping;
static inline uint16_t u16(const byte *b) { return b[0] | b[1] << 8; }
static inline int64_t ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return 1000LL * ts.tv_sec + ts.tv_nsec / 1000000;
}
static inline void putstr(json_object *obj, const char *key, const char *value) {
    json_object_object_add(obj, key, json_object_new_string(value));
}
static inline void putnum(json_object *obj, const char *key, int64_t value) {
    json_object_object_add(obj, key, json_object_new_int64(value));
}

struct field {
    const char *key, *label, *unit, *device_class;
};
// The name and AD structure belong to the same report and expire with it.
// A match may supply a static model name and a protocol-specific encryption flag.
struct advertisement {
    const byte *data, *name, *uuids;
    int len, name_len, uuid_len;
    const char *model;
    bool encrypted;
};
struct device;
struct driver {
    const char *id, *model, *manufacturer;
    bool (*matches)(struct advertisement *ad);
    const char *(*read)(int fd, json_object *sample);
    const struct field *fields;
    const char *(*decode)(struct device *, const byte *, int, json_object *);
};
extern const struct driver lywsd03mmc, mibeacon, bthome, qingping, govee, thermopro;
bool reading(json_object *o, const char *field, double value);
extern const struct driver *const drivers[];
struct device {
    const char *name, *model;
    byte address[7]; // BGAPI wire order, followed by address type
    const struct driver *driver;
    int interval;
    int64_t next, last;
    const char *error, *publish;
    json_object *sample, *pending, *readings;
    int64_t seen, received;
    time_t timestamp;
    const char *decode_error;
    unsigned reports, encrypted, accepted, duplicates;
    bool key_file, key_checked, key_loaded, have_counter;
    byte key[16];
    uint32_t counter;
};
struct broker {
    const char *host, *topic, *username, *discovery;
    int port;
    bool tls, ca_file, password;
};
const char *gatt_notify(int fd, const byte *service, const byte *characteristic, byte *value,
                        int len);
const char *radio_read(struct device *device, json_object *sample);
const char *radio_scan(json_object *found, struct device *devices, int count);
const char *publish(const struct broker *broker, const struct device *device);
void identity(const byte *addr, char *id);
int configure(struct broker *broker, struct device *devices);
