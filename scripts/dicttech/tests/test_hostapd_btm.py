#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Exercise the prepared hostapd BTM and ESS timer paths with fake driver I/O."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


STUB = r"""
#include "utils/includes.h"
#include "utils/common.h"
#include "common/ieee802_11_defs.h"
#include <assert.h>
#include <stdbool.h>

#define CONFIG_IEEE80211BE
#define MAX_NUM_MLD_LINKS 3
struct config { int beacon_int; };
struct hostapd_data {
    struct config *iconf;
    struct { struct { int bss_transition_request_tx; } wnm; } openwrt_stats;
};
struct sta_info {
    u8 addr[ETH_ALEN];
    int timeout_next;
    struct { struct { bool valid; } links[MAX_NUM_MLD_LINKS]; } mld_info;
};
static int tx, removed, timers;
#undef wpa_printf
#define wpa_printf(...) ((void) 0)
#define STA_DISASSOC_FROM_CLI 1
#define wpa_auth_pmksa_remove(auth, addr) (++removed)
#define eloop_cancel_timeout(...) ((void) 0)
#define eloop_register_timeout(s, us, ...) do { \
    assert((s) == 15 && (us) == 360000); ++timers; \
} while (0)
#define wnm_ap_get_own_addr(hapd, sta) ((sta)->addr)
#define hostapd_drv_send_mlme(...) tx
#define wnm_bss_tm_req_tx(...) tx
#define ap_sta_is_mld(hapd, sta) ((sta)->mld_info.links[0].valid)
"""

TEST = r"""
int main(void)
{
    struct config config = { .beacon_int = 100 };
    struct hostapd_data ap = { .iconf = &config };
    struct sta_info sta = {};
    u8 steer = WNM_BSS_TM_REQ_DISASSOC_IMMINENT;
    u8 ess = steer | WNM_BSS_TM_REQ_ESS_DISASSOC_IMMINENT;
#define btm(mode, timer) wnm_send_bss_tm_req(&ap, &sta, mode, timer, 1, \
                                             NULL, 1, NULL, NULL, 0, NULL, 0)
    assert(!btm(steer, 150));
    assert(!removed && timers == 1 && sta.timeout_next == STA_DISASSOC_FROM_CLI);
    assert(!btm(ess, 150));
    assert(removed == 1 && timers == 2);
    assert(!wnm_send_ess_disassoc_imminent(&ap, &sta, "", 150));
    assert(removed == 2 && timers == 3);
    assert(!btm(ess, 0));
    assert(!wnm_send_ess_disassoc_imminent(&ap, &sta, "", 0));
    sta.mld_info.links[0].valid = sta.mld_info.links[1].valid = true;
    assert(!btm(steer | WNM_BSS_TM_REQ_LINK_REMOVAL_IMMINENT, 150));
    tx = -1;
    assert(btm(ess, 150) == -1);
    assert(wnm_send_ess_disassoc_imminent(&ap, &sta, "", 150) == -1);
    assert(removed == 2 && timers == 3);
}
"""


def main(root):
    source = (root / 'src/ap/wnm_ap.c').read_text()
    body = ''
    for name in ('static void set_disassoc_timer', 'int wnm_send_ess_disassoc_imminent',
                 'int wnm_send_bss_tm_req'):
        start = source.index(name + '(')
        body += source[start:source.index('\n}\n', start) + 3]
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    with tempfile.TemporaryDirectory(prefix='btm-') as directory:
        exe = Path(directory) / 'btm'
        subprocess.run([*cc, '-std=gnu11', '-I', root / 'src', '-I', root / 'src/utils',
                        '-x', 'c', '-', '-o', exe], input=STUB + body + TEST, text=True, check=True)
        subprocess.run([exe], check=True)
    print('PASS BTM steering, ESS disassociation and MLD link removal')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
