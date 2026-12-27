#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Run i802_get_inact_sec from a prepared hostapd source tree with fake netlink."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

STUB = r"""
#include <assert.h>
#include <errno.h>
#include <string.h>
typedef unsigned char u8;
struct hostap_sta_driver_data {
    unsigned long inactive_msec, link_inactive_msec[16];
    unsigned valid_links;
};
struct i802_bss { void *drv; };
struct nl_msg { int unused; };
#define os_memset memset
#define for_each_link(mask, i) for ((i)=0; (i)<16; (i)++) if ((mask) & (1u<<(i)))
enum { ETH_ALEN=6, NL80211_ATTR_MAC, NL80211_CMD_GET_STATION };
static struct nl_msg msg;
static int get_rc, queries, fail_alloc, fail_put, released, dump_rc;
static struct hostap_sta_driver_data dump;
static const u8 mac[6] = {2, 0, 0, 0, 0, 1};
static int i802_read_sta_data(void *priv, struct hostap_sta_driver_data *d,
                              const u8 *addr) {
    assert(d->inactive_msec == -1UL && addr == mac);
    *d = dump;
    return dump_rc;
}
static struct nl_msg *nl80211_bss_msg(struct i802_bss *b, int flags, int cmd) {
    assert(!flags && cmd == NL80211_CMD_GET_STATION);
    ++queries;
    return fail_alloc ? NULL : &msg;
}
static int nla_put(struct nl_msg *m, int attr, int size, const u8 *addr) {
    assert(m == &msg && attr == NL80211_ATTR_MAC && size == 6 && addr == mac);
    return fail_put;
}
static void nlmsg_free(struct nl_msg *m) {
    if (m) ++released;
}
static int send_and_recv_cmd(void *drv, struct nl_msg *m) {
    assert(drv == &msg && m == &msg);
    ++released;
    return get_rc;
}
"""
TEST = r"""
int main(void) {
    struct i802_bss b = { .drv = &msg };
    dump.inactive_msec = -1UL;
    get_rc = -ENOENT;
    assert(i802_get_inact_sec(&b, mac) == -ENOENT && queries == 1);
    get_rc = 0; /* Station present again or metric not implemented. */
    assert(i802_get_inact_sec(&b, mac) == -1 && queries == 2);
    get_rc = -EINTR;
    assert(i802_get_inact_sec(&b, mac) == -1 && queries == 3);
    fail_alloc = 1;
    assert(i802_get_inact_sec(&b, mac) == -1 && queries == 4);
    fail_alloc = 0;
    fail_put = 1;
    assert(i802_get_inact_sec(&b, mac) == -1 && queries == 5 && released == 4);
    fail_put = 0;
    get_rc = -ENOENT;
    dump_rc = -EAGAIN;
    assert(i802_get_inact_sec(&b, mac) == -1);
    dump_rc = -ENOENT;
    assert(i802_get_inact_sec(&b, mac) == -ENOENT);
    dump_rc = 0;
    dump.inactive_msec = 0;
    assert(i802_get_inact_sec(&b, mac) == 0);
    dump.inactive_msec = 301999;
    assert(i802_get_inact_sec(&b, mac) == 301);
    dump.valid_links = 6;
    dump.link_inactive_msec[1] = 90000;
    dump.link_inactive_msec[2] = 190000;
    assert(i802_get_inact_sec(&b, mac) == 90);
    dump.inactive_msec = -1UL;
    assert(i802_get_inact_sec(&b, mac) == 90 && queries == 5);
}
"""


def main():
    source = (Path(sys.argv[1]) / 'src/drivers/driver_nl80211.c').read_text()
    start = source.index('static int i802_get_inact_sec(')
    end = source.index('\n}', start) + 2
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    with tempfile.TemporaryDirectory(prefix='hostapd-inactivity-') as tmp:
        exe = Path(tmp) / 'check'
        subprocess.run([*cc, '-std=c11', '-x', 'c', '-', '-o', exe],
                       input=STUB + source[start:end] + TEST, text=True, check=True)
        subprocess.run([exe], cwd=tmp, check=True)


if __name__ == '__main__':
    main()
