// SPDX-License-Identifier: GPL-2.0-only
// Silicon Labs BGAPI for the factory W1700K NCP, 115200 8N1, no flow control.
#define _GNU_SOURCE
#include "gateway.h"
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <termios.h>
#include <unistd.h>

enum { TIMEOUT = -1, INVALID = -2, EVENT = -3 };
enum { IDLE, SERVICE, CHARACTERISTIC, NOTIFY };
// One transaction per serial lock. The scanner never initiates connections.
static struct {
    json_object *found;
    struct device *devices;
    int count;
    const byte *peer, *uuid;
    byte service[4], ch[2], *value;
    int length, matches, stage, conn, result;
    bool opened, closed, done, got, bad;
} tx;

static int receive(int fd, byte *buf, int len, int64_t until) {
    int n = 0;
    struct pollfd p = {fd, POLLIN, 0};
    while (n < len) {
        int left = until - ms();
        if (left <= 0 || stopping)
            break;
        int r = poll(&p, 1, left);
        if (!r)
            break;
        if (r < 0 || !(p.revents & POLLIN))
            return -1;
        int chunk = read(fd, buf + n, len - n);
        if (chunk <= 0)
            return -1;
        n += chunk;
    }
    return n;
}

// Keep only fields received during this window. Never refresh absent measurements.
static void observe(struct device *d, const struct advertisement *ad) {
    d->seen = ms();
    d->reports++;
    json_object *sample = json_object_new_object();
    const char *err = d->model && (!ad->model || strcmp(d->model, ad->model))
                          ? "model"
                          : d->driver->decode(d, ad->data, ad->len, sample);
    if (!err) {
        d->model = ad->model;
        if (!d->pending)
            d->pending = json_object_new_object();
        json_object_object_foreach(sample, key, value) {
            json_object_object_add(d->pending, key, json_object_get(value));
        }
        d->received = d->seen;
        d->timestamp = time(NULL);
        d->accepted++;
        d->decode_error = NULL;
    } else if (!strcmp(err, "duplicate")) {
        d->duplicates++;
    } else if (strcmp(err, "no_objects") || (!d->accepted && !d->decode_error)) {
        // Xiaomi alternates identification frames and encrypted measurements.
        // Only a measurement can clear a key or authentication error.
        d->decode_error = err;
    }
    json_object_put(sample);
}
static void advertisement(int id, const byte *p, int n) {
    int offset = id == 0 ? 18 : id == 1 ? 17 : id == 2 ? 26 : -1;
    if (offset < 0 || n <= offset || n != offset + 1 + p[offset] || p[7] > 1)
        return;
    if (id == 2 && p[24] != 0) // fragmented extended advertisement
        return;
    // Validate the whole report before accepting a reading. Manufacturer data
    // may precede the complete local name. Never borrow a name from a prior scan.
    struct advertisement ad = {0};
    int manufacturers = 0;
    for (int k = offset + 1; k < n;) {
        int len = p[k++];
        if (!len || len > n - k)
            return;
        if (p[k] == 0x09) {
            if (ad.name)
                return;
            ad.name = p + k + 1;
            ad.name_len = len - 1;
        } else if (p[k] == 0xff) {
            manufacturers++;
        } else if (p[k] == 0x02 || p[k] == 0x03) {
            if (!(len & 1) || ad.uuids)
                return;
            ad.uuids = p + k + 1;
            ad.uuid_len = len - 1;
        }
        k += len;
    }
    const struct driver *match = NULL;
    struct advertisement selected = {0};
    for (int k = offset + 1; k < n; k += p[k] + 1) {
        ad.data = p + k + 1;
        ad.len = p[k];
        if (ad.data[0] == 0xff && manufacturers != 1)
            continue;
        for (int i = 0; drivers[i]; i++) {
            if (!drivers[i]->matches(&ad))
                continue;
            if (match) // Ambiguous report with more than one supported payload.
                return;
            match = drivers[i];
            selected = ad;
            break;
        }
    }
    if (!match)
        return;
    for (int j = 0; match->decode && j < tx.count; j++) {
        struct device *d = tx.devices + j;
        if (d->driver == match && !memcmp(d->address, p + 1, 7))
            observe(d, &selected);
    }
    if (!tx.found)
        return;
    char mac[18], key[24];
    snprintf(mac, sizeof(mac), "%02X:%02X:%02X:%02X:%02X:%02X", p[6], p[5], p[4], p[3], p[2], p[1]);
    snprintf(key, sizeof(key), "%s_%d", mac, p[7]);
    json_object *previous = json_object_object_get(tx.found, key);
    if (!previous && json_object_object_length(tx.found) >= MAX_DEVICES)
        return;
    json_object *o = json_object_new_object();
    putstr(o, "address", mac);
    putstr(o, "address_type", p[7] ? "random" : "public");
    putstr(o, "driver", match->id);
    if (selected.model)
        putstr(o, "model", selected.model);
    if (match->decode) {
        bool encrypted = selected.encrypted;
        if (previous && !strcmp(json_object_get_string(json_object_object_get(previous, "driver")), match->id))
            encrypted |= json_object_get_boolean(json_object_object_get(previous, "encrypted"));
        json_object_object_add(o, "encrypted", json_object_new_boolean(encrypted));
    }
    putnum(o, "rssi", (int8_t)p[id == 1 ? 13 : 9]);
    json_object_object_add(tx.found, key, o);
}
static void event(int cl, int id, const byte *p, int n) {
    if (cl == 5 && (tx.found || tx.devices))
        advertisement(id, p, n);
    if (cl == 6 && id == 0 && n >= 10 && tx.peer && p[8] == tx.conn) {
        if (memcmp(tx.peer, p, 7) || p[7] != 1)
            tx.bad = true;
        else
            tx.opened = true;
    }
    if (cl == 6 && id == 1 && n == 3 && p[2] == tx.conn)
        tx.closed = true;
    if (cl != 9 || !n || p[0] != tx.conn || !tx.opened)
        return;
    if (id == 6 && n == 3) {
        tx.done = true;
        tx.result = u16(p + 1);
    }
    if (tx.stage == SERVICE && id == 1 && n == 22 && p[5] == 16 && !memcmp(p + 6, tx.uuid, 16)) {
        tx.matches++;
        memcpy(tx.service, p + 1, 4);
    }
    if (tx.stage == CHARACTERISTIC && id == 2 && n == 21 && p[4] == 16 &&
        !memcmp(p + 5, tx.uuid, 16) && (p[3] & 16)) {
        tx.matches++;
        memcpy(tx.ch, p + 1, 2);
    }
    if (tx.stage == NOTIFY && id == 4 && n >= 7 && !memcmp(tx.ch, p + 1, 2) && p[3] == 0x1b &&
        !u16(p + 4) && !tx.got) {
        if (n != 7 + tx.length || p[6] != tx.length) {
            tx.bad = true;
            return;
        }
        memcpy(tx.value, p + 7, tx.length);
        tx.got = true;
    }
}
static int frame(int fd, int cl, int id, int64_t until) {
    byte h[4], p[2048];
    int n = receive(fd, h, 4, until);
    if (n == 0)
        return TIMEOUT;
    // A header may straddle the scan deadline. Finish it before issuing stop.
    if (n > 0 && n < 4 && !stopping) {
        int tail = receive(fd, h + n, 4 - n, ms() + 500);
        if (tail > 0)
            n += tail;
    }
    if (n != 4 || (h[0] & 0x78) != 0x20)
        return INVALID;
    n = h[1] + 256 * (h[0] & 7);
    if (receive(fd, p, n, ms() + 500) != n)
        return INVALID;
    if (h[0] & 128) {
        event(h[2], h[3], p, n);
        return EVENT;
    }
    if (h[2] != cl || h[3] != id || n < 2)
        return INVALID;
    if (cl == 6 && id == 4 && !u16(p)) {
        if (n != 3)
            return INVALID;
        tx.conn = p[2];
    }
    if (cl == 1 && id == 27 && (n != 18 || u16(p + 2) != 4 || u16(p + 4) != 2))
        return INVALID;
    return u16(p);
}
static int command(int fd, int cl, int id, const byte *p, int n) {
    byte buf[40] = {32, n, cl, id};
    if (stopping || n < 0 || n > 36)
        return INVALID;
    if (n)
        memcpy(buf + 4, p, n);
    if (write(fd, buf, n + 4) != n + 4)
        return INVALID;
    int64_t end = ms() + 2000;
    int rc;
    do {
        rc = frame(fd, cl, id, end);
    } while (rc == EVENT && ms() < end);
    return rc;
}
static bool wait_for(int fd, bool *flag, int timeout) {
    int64_t end = ms() + timeout;
    while (!*flag && !tx.closed && !stopping && ms() < end) {
        if (tx.bad && flag != &tx.closed)
            break;
        if (frame(fd, -1, -1, end) != EVENT)
            break;
    }
    return *flag;
}
static bool procedure(int fd, int id, byte *p, int n) {
    tx.done = false;
    tx.matches = 0;
    return !command(fd, 9, id, p, n) && wait_for(fd, &tx.done, 5500) && !tx.result && !tx.bad &&
           !tx.closed;
}
const char *gatt_notify(int fd, const byte *service, const byte *characteristic, byte *value,
                        int len) {
    byte req[22] = {tx.conn, 16};
    tx.stage = SERVICE;
    tx.uuid = service;
    memcpy(req + 2, service, 16);
    if (!procedure(fd, 2, req, 18) || tx.matches != 1)
        return "service";
    tx.stage = CHARACTERISTIC;
    tx.uuid = characteristic;
    memcpy(req + 1, tx.service, 4);
    req[5] = 16;
    memcpy(req + 6, characteristic, 16);
    if (!procedure(fd, 4, req, 22) || tx.matches != 1)
        return "characteristic";
    tx.stage = NOTIFY;
    tx.value = value;
    tx.length = len;
    tx.got = false;
    memcpy(req + 1, tx.ch, 2);
    req[3] = 1;
    if (!procedure(fd, 5, req, 4))
        return "subscribe";
    bool valid = wait_for(fd, &tx.got, 12500) && !tx.bad && !tx.closed;
    tx.stage = IDLE;
    req[3] = 0;
    if (!tx.closed && !stopping && !procedure(fd, 5, req, 4))
        return "unsubscribe";
    return valid ? NULL : "notification";
}
static const char *collect(int fd, struct device *d, json_object *sample) {
    byte req[8];
    memcpy(req, d->address, 7);
    req[7] = 1;
    tx.peer = d->address;
    if (command(fd, 6, 4, req, 8))
        return "connect";
    const char *err = "peer";
    if (wait_for(fd, &tx.opened, 10500) && !tx.bad && !tx.closed)
        err = d->driver->read(fd, sample);
    // Complete teardown even when procd requested a stop during a GATT procedure.
    int stop = stopping;
    stopping = 0;
    if (!tx.closed) {
        byte handle = tx.conn;
        if (command(fd, 6, 5, &handle, 1) || !wait_for(fd, &tx.closed, 5500))
            err = "disconnect";
    }
    if (stop)
        stopping = stop;
    return err;
}
static bool stop_scan(int fd) {
    if (command(fd, 5, 5, NULL, 0))
        return false;
    // The MG21 can queue a final report behind the stop response. Closing
    // the UART between its header and payload breaks the next hello. Keep
    // parsing complete events until the line is quiet, with a bounded wait.
    int64_t end = ms() + 500;
    while (!stopping && ms() < end) {
        int rc = frame(fd, -1, -1, ms() + 10);
        if (rc != EVENT)
            return rc == TIMEOUT;
    }
    return false;
}
static const char *discover(int fd, json_object *found) {
    byte params[] = {0, 16, 0, 16, 0}, start[] = {1, 2};
    tx.found = found;
    if (command(fd, 5, 6, params, 5))
        return "scan_parameters";
    int rc = command(fd, 5, 3, start, 2);
    if (rc > 0)
        return "scan_start";
#ifdef TEST_PTY
    int64_t end = ms() + 450;
#else
    int64_t end = ms() + 12500;
#endif
    while (!rc && ms() < end && !stopping) {
        int r = frame(fd, -1, -1, end);
        if (r == TIMEOUT)
            break;
        if (r != EVENT) {
            rc = 1;
            break;
        }
    }
    int stop = stopping;
    stopping = 0;
    if (!stop_scan(fd))
        rc = 1;
    if (stop)
        stopping = stop;
    return (rc || stop) ? "scan_failed" : NULL;
}
static const char *transaction(struct device *d, json_object *data, int count) {
#ifdef TEST_PTY
    const char *path = getenv("PTY");
    if (!path)
        return "uart";
#else
    const char *path = "/dev/ttyS1";
    FILE *board = fopen("/tmp/sysinfo/board_name", "r");
    char name[64];
    bool supported = board && fgets(name, sizeof(name), board);
    if (supported) {
        name[strcspn(name, "\r\n")] = 0;
        supported = !strcmp(name, "gemtek,w1700k-ubi");
    }
    if (board)
        fclose(board);
    if (!supported)
        return "board";
#endif
    memset(&tx, 0, sizeof(tx));
    tx.conn = -1;
    int fd = open(path, O_RDWR | O_NOCTTY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        return "uart";
    // musl may leave the trailing control characters beyond the kernel ABI untouched.
    struct termios old = {0}, now, check = {0};
    if (flock(fd, LOCK_EX | LOCK_NB) || tcgetattr(fd, &old) || ioctl(fd, TIOCEXCL) < 0) {
        close(fd);
        return "busy";
    }
    now = old;
    cfmakeraw(&now);
    now.c_cflag &= ~(CSTOPB | PARENB | CRTSCTS | CSIZE | HUPCL);
    now.c_cflag |= CS8 | CLOCAL | CREAD;
    now.c_iflag &= ~(IXON | IXOFF | IXANY);
    const char *err = "uart";
    if (!cfsetispeed(&now, B115200) && !cfsetospeed(&now, B115200) &&
        !tcsetattr(fd, TCSANOW, &now) && !tcgetattr(fd, &check) && cfgetospeed(&check) == B115200) {
        err = "bgapi";
        if (!command(fd, 1, 0, NULL, 0) && !command(fd, 1, 27, NULL, 0)) {
            if (count) {
                tx.devices = d;
                tx.count = count;
            }
            err = d && !count ? collect(fd, d, data) : discover(fd, data);
        }
    }
    if (tcsetattr(fd, TCSANOW, &old) || tcgetattr(fd, &check) || old.c_cflag != check.c_cflag ||
        old.c_lflag != check.c_lflag || old.c_iflag != check.c_iflag ||
        old.c_oflag != check.c_oflag || memcmp(old.c_cc, check.c_cc, NCCS))
        err = "restore";
    if (ioctl(fd, TIOCNXCL) < 0)
        err = "restore";
    close(fd);
    return err;
}
const char *radio_read(struct device *device, json_object *sample) {
    return transaction(device, sample, 0);
}
const char *radio_scan(json_object *found, struct device *devices, int count) {
    return transaction(devices, found, count);
}
