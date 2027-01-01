// SPDX-License-Identifier: GPL-2.0-only
#include "gateway.h"
#include <errno.h>
#include <fcntl.h>
#include <mosquitto.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

// Each publish runs in a short-lived child. Even DNS and TLS setup are
// bounded, and a lost broker cannot hold the serial lock or queue old data.
static int connected, pending;
static void on_connect(struct mosquitto *m, void *u, int rc) {
    (void)m;
    (void)u;
    connected = rc ? -1 : 1;
}
static void on_publish(struct mosquitto *m, void *u, int mid) {
    (void)m;
    (void)u;
    (void)mid;
    pending--;
}
static bool send_json(struct mosquitto *m, const char *topic, json_object *o, bool retain) {
    const char *data = json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN);
    pending++;
    return !mosquitto_publish(m, NULL, topic, strlen(data), data, 1, retain);
}

static bool announce(struct mosquitto *m, const struct broker *b, const struct device *d,
                     const char *id, const char *topic, const struct field *f) {
    char unique[96], path[256], tmpl[96];
    snprintf(unique, sizeof(unique), "ble_%s_%s", id, f->key);
    snprintf(path, sizeof(path), "%s/%s/%s/config", b->discovery,
             f->unit ? "sensor" : "binary_sensor", unique);
    snprintf(tmpl, sizeof(tmpl), "{{ value_json.%s }}", f->key);
    json_object *cfg = json_object_new_object(), *dev = json_object_new_object();
    putstr(dev, "identifiers", id);
    putstr(dev, "name", d->name);
    putstr(dev, "manufacturer", d->driver->manufacturer);
    putstr(dev, "model", d->model ? d->model : d->driver->model);
    json_object_object_add(cfg, "device", dev);
    putstr(cfg, "unique_id", unique);
    if (d->driver->decode) {
        char scalar[192];
        snprintf(scalar, sizeof(scalar), "%s/%s", topic, f->key);
        putstr(cfg, "state_topic", scalar);
    } else {
        putstr(cfg, "state_topic", topic);
        putstr(cfg, "value_template", tmpl);
    }
    putstr(cfg, "name", f->label);
    putstr(cfg, "device_class", f->device_class);
    if (f->unit) {
        putstr(cfg, "state_class", "measurement");
        putstr(cfg, "unit_of_measurement", f->unit);
    } else {
        putstr(cfg, "payload_on", "1");
        putstr(cfg, "payload_off", "0");
    }
    putnum(cfg, "expire_after", d->interval * 3);
    bool ok = send_json(m, path, cfg, true);
    json_object_put(cfg);
    return ok;
}
static bool credentials(struct mosquitto *m, const struct broker *b) {
    if (!*b->username)
        return !b->password;
    char secret[1026] = {0};
    if (b->password) {
        int fd = open(PASSWORD, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
        struct stat st;
        if (fd < 0)
            return false;
        bool safe = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == geteuid() &&
                    !(st.st_mode & 077) && st.st_size > 0 && st.st_size < (off_t)sizeof(secret);
        ssize_t n = safe ? read(fd, secret, sizeof(secret) - 1) : -1;
        close(fd);
        if (n <= 0 || n != st.st_size || memchr(secret, 0, n))
            return false;
        if (secret[n - 1] == '\n')
            secret[--n] = 0;
        if (!n || strpbrk(secret, "\r\n"))
            return false;
    }
    return !mosquitto_username_pw_set(m, b->username, b->password ? secret : NULL);
}

static int deliver(const struct broker *b, const struct device *d) {
    char id[24], topic[160];
    identity(d->address, id);
    snprintf(topic, sizeof(topic), "%s/%s/state", b->topic, id);
    if (mosquitto_lib_init())
        return 1;
    struct mosquitto *m = mosquitto_new(NULL, true, NULL);
    if (!m)
        return 1;
    if (!credentials(m, b))
        return 2;
    const char *ca = b->ca_file ? MQTT_CA : "/etc/ssl/certs/ca-certificates.crt";
    if (b->tls && mosquitto_tls_set(m, ca, NULL, NULL, NULL, NULL))
        return 3;
    mosquitto_connect_callback_set(m, on_connect);
    mosquitto_publish_callback_set(m, on_publish);
    if (mosquitto_connect(m, b->host, b->port, 30))
        return 1;
    while (!connected)
        if (mosquitto_loop(m, 250, 1))
            return 1;
    if (connected < 0)
        return 4;
    if (*b->discovery)
        for (const struct field *f = d->driver->fields; f->key; f++) {
            json_object *value = json_object_object_get(d->sample, f->key);
            if (!value)
                continue;
            if (!announce(m, b, d, id, topic, f))
                return 1;
            if (d->driver->decode) {
                char scalar[192];
                snprintf(scalar, sizeof(scalar), "%s/%s", topic, f->key);
                if (!send_json(m, scalar, value, false))
                    return 1;
            }
        }
    if (!send_json(m, topic, d->sample, false))
        return 1;
    while (pending)
        if (mosquitto_loop(m, 250, 1))
            return 1;
    mosquitto_disconnect(m);
    mosquitto_destroy(m);
    mosquitto_lib_cleanup();
    return 0;
}
const char *publish(const struct broker *b, const struct device *d) {
    if (!*b->host)
        return "disabled";
    pid_t pid = fork();
    if (!pid) {
        signal(SIGTERM, SIG_DFL);
        signal(SIGINT, SIG_DFL);
        signal(SIGALRM, SIG_DFL);
        alarm(10);
        _exit(deliver(b, d));
    }
    if (pid < 0)
        return "fork";
    int status;
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR)
            return "wait";
        if (stopping)
            kill(pid, SIGTERM);
    }
    if (!WIFEXITED(status))
        return "timeout";
    switch (WEXITSTATUS(status)) {
    case 0:
        return "ok";
    case 2:
        return "credentials";
    case 3:
        return "tls";
    case 4:
        return "rejected";
    default:
        return "transport";
    }
}
