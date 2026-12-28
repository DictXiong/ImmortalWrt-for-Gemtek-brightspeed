// SPDX-License-Identifier: GPL-2.0-only
#include "gateway.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

volatile sig_atomic_t stopping;
static void stop(int sig) { stopping = sig; }
static int acquire(const char *path) {
    int fd = open(path, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0)
        return -1;
    if (flock(fd, LOCK_EX | LOCK_NB)) {
        close(fd);
        return -1;
    }
    return fd;
}
static void save(const char *path, json_object *o) {
    char temp[128];
    snprintf(temp, sizeof(temp), "%s.new", path);
    if (!json_object_to_file_ext(temp, o, JSON_C_TO_STRING_PLAIN))
        rename(temp, path);
    json_object_put(o);
}
static void snapshot(const struct device *devices, int n) {
    json_object *state = json_object_new_object(), *items = json_object_new_array();
    for (int i = 0; i < n; i++) {
        const struct device *d = devices + i;
        char id[24];
        identity(d->address, id);
        json_object *item = json_object_new_object();
        putstr(item, "id", id);
        putstr(item, "name", d->name);
        putstr(item, "driver", d->driver->id);
        putstr(item, "status",
               !d->sample                               ? (d->error ? "offline" : "waiting")
               : ms() - d->last >= 3000LL * d->interval ? "offline"
               : d->error                               ? "retrying"
                                                        : "online");
        if (d->error)
            putstr(item, "error", d->error);
        if (d->sample) {
            json_object_object_add(item, "last_sample", json_object_get(d->sample));
            putstr(item, "mqtt", d->publish);
            putnum(item, "last_ms", d->last);
            putnum(item, "interval", d->interval);
        }
        json_object_array_add(items, item);
    }
    json_object_object_add(state, "devices", items);
    save(RUN "/state", state);
}

static int serve(void) {
    int lock = acquire(RUN "/daemon.lock");
    if (lock < 0)
        return 1;
    struct broker b = {0};
    struct device devices[MAX_DEVICES] = {0};
    int n = configure(&b, devices);
    unlink(RUN "/state");
    if (n <= 0) {
        if (n < 0)
            fprintf(stderr, "ble-gateway: invalid or empty configuration\n");
        return n < 0 ? 1 : 0;
    }
    snapshot(devices, n);
    int index = 0;
    while (!stopping) {
        struct device *d = &devices[index];
        index = (index + 1) % n;
        if (d->next > ms()) {
            if (!index)
                sleep(1);
            continue;
        }
        int radio = acquire(RUN "/radio.lock");
        if (radio < 0) {
            sleep(1);
            continue;
        }
        json_object *sample = json_object_new_object();
        d->error = radio_read(d, sample);
        close(radio);
        if (!d->error && !stopping) {
            char id[24];
            identity(d->address, id);
            putstr(sample, "id", id);
            putstr(sample, "driver", d->driver->id);
            putnum(sample, "timestamp", time(NULL));
            d->last = ms();
            json_object_put(d->sample);
            d->sample = sample;
            d->publish = publish(&b, d);
        } else
            json_object_put(sample);
        d->next = ms() + 1000LL * d->interval;
        snapshot(devices, n);
#ifdef TEST_PTY
        if (!index && getenv("ONCE"))
            break;
#endif
    }
#ifndef TEST_PTY
    unlink(RUN "/state");
#endif
    close(lock);
    return 0;
}

static int scan(void) {
    int lock = acquire(RUN "/radio.lock");
    if (lock < 0) {
        puts("{\"result\":\"busy\"}");
        return 0;
    }
    unlink(RUN "/scan");
    // rpcd must return immediately, including when regular polling is disabled.
    pid_t pid = fork();
    if (pid) {
        close(lock);
        puts(pid < 0 ? "{\"result\":\"failed\"}" : "{\"result\":\"started\"}");
        return 0;
    }
    setsid();
    for (int i = 0; i < 3; i++)
        close(i);
    int nullfd = open("/dev/null", O_RDWR);
    if (nullfd >= 0) {
        dup2(nullfd, 1);
        dup2(nullfd, 2);
    }
    json_object *result = json_object_new_object(), *found = json_object_new_object();
    const char *err = radio_scan(found);
    putnum(result, "at", ms() / 1000);
    putstr(result, "result", err ? err : "done");
    if (!err)
        json_object_object_add(result, "found", found);
    save(RUN "/scan", result);
    close(lock);
    _exit(0);
}
static void status(void) {
    // Never infer a running daemon from a stale snapshot after a crash.
    int fd = open(RUN "/daemon.lock", O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    bool running = fd >= 0 && flock(fd, LOCK_SH | LOCK_NB) < 0 && errno == EWOULDBLOCK;
    if (fd >= 0)
        close(fd);
    json_object *o = running ? json_object_from_file(RUN "/state") : NULL;
    if (!o)
        o = json_object_new_object();
    json_object_object_add(o, "running", json_object_new_boolean(running));
    json_object *catalog = json_object_new_object();
    for (int i = 0; drivers[i]; i++) {
        const struct driver *driver = drivers[i];
        json_object *description = json_object_new_object(), *fields = json_object_new_array();
        putstr(description, "model", driver->model);
        putstr(description, "manufacturer", driver->manufacturer);
        for (const struct field *f = driver->fields; f->key; f++) {
            json_object *field = json_object_new_object();
            putstr(field, "key", f->key);
            putstr(field, "label", f->label);
            putstr(field, "unit", f->unit);
            json_object_array_add(fields, field);
        }
        json_object_object_add(description, "fields", fields);
        json_object_object_add(catalog, driver->id, description);
    }
    json_object_object_add(o, "drivers", catalog);
    json_object *items = json_object_object_get(o, "devices");
    if (items) {
        for (size_t i = 0; i < json_object_array_length(items); i++) {
            json_object *item = json_object_array_get_idx(items, i);
            json_object *last = json_object_object_get(item, "last_ms");
            if (!last)
                continue;
            int64_t age = (ms() - json_object_get_int64(last)) / 1000;
            json_object_object_del(item, "last_ms");
            putnum(item, "age", age);
            if (age >= 3 * json_object_get_int(json_object_object_get(item, "interval")))
                putstr(item, "status", "offline");
        }
    }
    json_object *scan = json_object_from_file(RUN "/scan");
    if (scan) {
        int64_t age = ms() / 1000 - json_object_get_int64(json_object_object_get(scan, "at"));
        if (age >= 0 && age < DISCOVERY_TTL)
            json_object_object_add(o, "scan", scan);
        else {
            json_object_put(scan);
            unlink(RUN "/scan");
        }
    }
    puts(json_object_to_json_string_ext(o, JSON_C_TO_STRING_PLAIN));
    json_object_put(o);
}
int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "list")) {
        puts("{\"status\":{},\"scan\":{}}");
        return 0;
    }
    umask(077);
    if (mkdir(RUN, 0700) < 0 && errno != EEXIST)
        return 1;
    struct stat st;
    if (lstat(RUN, &st) || !S_ISDIR(st.st_mode) || st.st_uid != geteuid() || (st.st_mode & 077))
        return 1;
    struct sigaction sa = {.sa_handler = stop};
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGHUP, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);
    if (argc == 2 && !strcmp(argv[1], "run"))
        return serve();
    if (argc != 3 || strcmp(argv[1], "call"))
        return 1;
    if (!strcmp(argv[2], "scan"))
        return scan();
    if (strcmp(argv[2], "status"))
        return 1;
    status();
    return 0;
}
