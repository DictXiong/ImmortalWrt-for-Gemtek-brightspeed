#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Exercise MLD link scans, the single-link transition and pending TX.

Pass the unpacked and patched hostapd and backports roots. This runs the
decision code with host stubs. It cannot test over-the-air timing or RCU.
"""

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile


STUBS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
#define CONFIG_IEEE80211BE
enum { WLAN_FC_PROTECTED = 1, WLAN_STA_MFP = 2, WLAN_STA_ASSOC = 4, WLAN_STA_AUTH = 8 };
enum { WLAN_AUTH_OPEN, WLAN_AUTH_SAE, WLAN_AUTH_FT };
enum { WLAN_STATUS_SUCCESS, WLAN_STATUS_AP_UNABLE_TO_HANDLE_NEW_STA,
       WLAN_STATUS_UNSPECIFIED_FAILURE };
enum { ParseFailed = -1, NL80211_IFTYPE_AP = 1, IEEE80211_STA_AUTHORIZED };
struct wpa_state_machine { int mld_assoc_link_id; };
struct ieee802_11_elems { bool basic_mle; };
struct bss { bool mld_ap, wpa; };
struct iface { bool drv_flags; };
struct hostapd_data { struct bss *conf; struct iface *iface; u8 mld_link_id; };
struct mld_info { bool mld_sta; unsigned links; };
struct ieee80211_sub_if_data {
    struct { unsigned type, valid_links; bool mld; } vif;
};
struct sta_info {
    struct wpa_state_machine *wpa_sm;
    unsigned flags, auth_alg, mld_assoc_link_id;
    struct mld_info mld_info;
    bool sa_query_timed_out, non_mld_peer, other_link_assoc;
    struct ieee80211_sub_if_data *sdata;
    struct { bool mlo; unsigned valid_links; } sta;
    bool uploaded;
    int sta_state;
};
#define FULL_AP_CLIENT_STATE_SUPP(flags) (flags)
#define get_ml_ie(ies, len, type) ((len) && *(ies) ? (ies) : NULL)
#define os_memset memset
#define ap_sta_mld_info_copy(dst, src) (*(dst) = *(src))
#define ap_sta_free_sta_profile(info) ((void)0)
#define set_wpa_sm_for_each_partner_link(hapd, sta, sm) ((void)0)
#define wpa_printf(...) ((void)0)
#define ieee80211_vif_is_mld(v) ((v)->mld)
#define hweight16(value) __builtin_popcount(value)
#define sta_info_destroy_sync(sta, expedite) (expedite)

static int ieee802_11_parse_elems(const u8 *ies, size_t len, struct ieee802_11_elems *e, int log)
{
    (void)log;
    if (!len)
        return ParseFailed;
    e->basic_mle = *ies != 0;
    return 0;
}

static struct wpa_state_machine old_sm = { .mld_assoc_link_id = 3 };
static struct wpa_state_machine fresh_sm = { .mld_assoc_link_id = -1 };
static struct {
    unsigned policy, early, reset, restore, partner_removals, replies, callbacks;
    bool fail_reset;
} seen;
#define hostapd_ubus_handle_event(hapd, req) (seen.policy++, policy)
#define ap_sta_remove_link_sta(hapd, sta) (seen.partner_removals++)
#define ap_sta_re_add(hapd, sta) (seen.fail_reset ? -1 : 0)
#define hostapd_ml_handle_assoc_cb(hapd, sta, ok) (seen.callbacks++)

/* Exercise the real reset and restore routines. Track which state machine
 * each drops, and whether policy has run before releasing the old one.
 */
static void ap_sta_free_wpa_sm(struct hostapd_data *hapd, struct sta_info *sta)
{
    if (sta->wpa_sm == &old_sm) {
        seen.reset++;
        if (!seen.policy)
            seen.early++;
    } else {
        assert(sta->wpa_sm == &fresh_sm);
        seen.restore++;
    }
    sta->wpa_sm = NULL;
}
#define ERR_PTR(code) ((struct sta_info *)(intptr_t)(code))
#define sta_info_get(sdata, addr) (&old_peer)
static struct sta_info old_peer;

struct wpa_ssid { int *freq_list; };
struct wpa_bss {
    struct { int freq; u8 bssid[6]; } mld_links[3];
    u16 missing, removed;
};
struct wpa_supplicant {
    struct wpa_ssid *ml_connect_probe_ssid;
    struct wpa_bss *ml_connect_probe_bss;
    u16 ml_probe_scanned_links;
    u8 next_scan_bssid[6];
    int next_scan_bssid_wildcard_ssid, frequency, scans, associations;
};
#define BIT(n) (1U << (n))
#define for_each_link(mask, i) for ((i) = 0; (i) < 3; (i)++) if ((mask) & BIT(i))
#define ETH_ALEN 6
#define os_memcpy memcpy
#define wpa_dbg(...) ((void)0)
#define wpa_msg(...) ((void)0)
#define wpa_bss_get_usable_links(w, b, s, m) (*(m) = (b)->missing)
#define wpa_bss_parse_reconf_ml_element(w, b) ((b)->removed)
#define wpas_ml_scan_prepare(w, s, f) ((w)->frequency = (f), 0)
#define wpa_supplicant_req_scan(w, a, b) ((w)->scans++)
#define wpa_supplicant_associate(w, b, s) ((w)->associations++)
'''

CASES = r'''
static void test_missing_links(void)
{
    int allowed[] = { 5180, 6115, 0 };
    struct wpa_ssid ssid = { .freq_list = allowed };
    struct wpa_bss bss = {
        .mld_links = { { 2412, { 1 } }, { 5180, { 2 } }, { 6115, { 3 } } },
        .missing = BIT(0) | BIT(1) | BIT(2),
        .removed = BIT(2),
    };
    struct wpa_supplicant w = {
        .ml_connect_probe_ssid = &ssid, .ml_connect_probe_bss = &bss,
    };

    /* Skip the excluded link and scan the next allowed BSSID once. */
    assert(!freq_allowed(allowed, 2412));
    assert(ml_link_probe_scan(&w));
    assert(w.frequency == 5180 && w.next_scan_bssid[0] == 2);
    assert(w.ml_probe_scanned_links == BIT(1) && w.scans == 1 && !w.associations);
    /* No eligible links left. Complete the pending association. */
    assert(ml_link_probe_scan(&w));
    assert(w.scans == 1 && w.associations == 1);
    assert(!w.ml_connect_probe_ssid && !w.ml_connect_probe_bss);
    assert(!ml_link_probe_scan(&w));

    /* A missing frequency list leaves all valid channels available. */
    ssid.freq_list = NULL;
    w.ml_probe_scanned_links = 0;
    assert(ml_link_missing_scan(&w, &bss, &ssid));
    assert(w.frequency == 2412 && w.next_scan_bssid[0] == 1);
    bss.mld_links[0].freq = 0;
    w.ml_probe_scanned_links = 0;
    assert(ml_link_missing_scan(&w, &bss, &ssid));
    assert(w.frequency == 5180 && w.scans == 3);
}

static void test_transition(bool retained, unsigned alg, int policy, bool fail_reset)
{
    struct bss conf = { .mld_ap = true, .wpa = true };
    struct iface iface = { .drv_flags = true };
    struct hostapd_data hapd = { &conf, &iface, 1 };
    struct sta_info sta = {
        .wpa_sm = &old_sm, .flags = WLAN_STA_MFP | WLAN_STA_ASSOC,
        .sa_query_timed_out = true, .auth_alg = alg, .mld_assoc_link_id = 3,
        .mld_info = { retained, retained ? 10 : 0 }, .non_mld_peer = retained,
    };
    u8 slo = 0, mlo = 1;

    memset(&seen, 0, sizeof(seen));
    seen.fail_reset = fail_reset;
    int resp = associate(&hapd, &sta, true, 0, &slo, 1, false, false, policy);
    assert(seen.policy == 1 && seen.replies == 1);
    assert(!seen.early);
    if (policy) {
        assert(resp == policy && seen.restore == 1 && !seen.reset);
        assert(!seen.partner_removals && sta.wpa_sm == &old_sm);
        assert(sta.mld_assoc_link_id == 3 && ap_sta_is_mld(&hapd, &sta) == retained);
        assert(sta.mld_info.links == (retained ? 10 : 0));
        /* The retained association owns its links again, but the response
         * and both TX status outcomes still belong to the single-link peer.
         */
        assert(sta.non_mld_peer == retained);
        tx_status(&hapd, &sta, true);
        tx_status(&hapd, &sta, false);
        assert(!seen.callbacks);
        if (retained) {
            classify(&hapd, &sta, &mlo, 1);
            assert(!sta.non_mld_peer && ap_sta_peer_is_mld(&hapd, &sta));
            tx_status(&hapd, &sta, true);
            tx_status(&hapd, &sta, false);
            assert(seen.callbacks == 2);
        }
    } else {
        assert(resp == (fail_reset ? WLAN_STATUS_AP_UNABLE_TO_HANDLE_NEW_STA : 0));
        assert(seen.reset == 1 && !seen.restore && seen.partner_removals == 1);
        assert(sta.wpa_sm == &fresh_sm && !sta.non_mld_peer);
        assert(!ap_sta_is_mld(&hapd, &sta) && !sta.mld_info.links);
    }
}

int main(void)
{
    struct bss conf = { .mld_ap = true, .wpa = true };
    struct iface iface = { .drv_flags = true };
    struct hostapd_data hapd = { &conf, &iface, 1 };
    struct sta_info sta = {
        .wpa_sm = &old_sm, .flags = WLAN_STA_MFP, .sa_query_timed_out = true,
        .auth_alg = WLAN_AUTH_SAE,
    };
    u8 mle = 0;
    test_missing_links();
    assert(!wpa_auth_sta_is_mld(NULL));
    for (int retained = 0; retained <= 1; retained++) {
        for (unsigned alg = WLAN_AUTH_OPEN; alg <= WLAN_AUTH_SAE; alg++) {
            test_transition(retained, alg, 37, false);
            test_transition(retained, alg, 0, false);
            test_transition(retained, alg, 0, true);
        }
        sta.mld_info.mld_sta = retained;
        assert(replace(&hapd, &sta, true, 0, &mle, 1, false, false));
        assert(!replace(&hapd, &sta, false, 0, &mle, 1, false, false));
        assert(!replace(&hapd, &sta, true, WLAN_FC_PROTECTED, &mle, 1, false, false));
        assert(!replace(&hapd, &sta, true, 0, &mle, 0, false, false));
        assert(!replace(&hapd, &sta, true, 0, &mle, 1, true, false));
        assert(!replace(&hapd, &sta, true, 0, &mle, 1, false, true));
        mle = 1;
        assert(!replace(&hapd, &sta, true, 0, &mle, 1, false, false));
        mle = 0;
#define NEGATIVE(field, value) do { \
    typeof(field) old = field; field = (value); \
    assert(!replace(&hapd, &sta, true, 0, &mle, 1, false, false)); \
    field = old; \
} while (0)
        NEGATIVE(old_sm.mld_assoc_link_id, -1);
        NEGATIVE(conf.mld_ap, false);
        NEGATIVE(conf.wpa, false);
        NEGATIVE(iface.drv_flags, false);
        NEGATIVE(sta.flags, WLAN_STA_ASSOC);
        NEGATIVE(sta.auth_alg, WLAN_AUTH_FT);
        NEGATIVE(sta.sa_query_timed_out, false);
        NEGATIVE(sta.other_link_assoc, true);
    }

    assert(pending(true, true) == ERR_PTR(-ENOENT));
    assert(!pending(true, false));
    assert(!pending(false, true));
    assert(pending(false, false) == &old_peer);

    struct ieee80211_sub_if_data ap = { .vif = { NL80211_IFTYPE_AP, 3, true } };
    sta.sdata = &ap;
    sta.uploaded = true;
    sta.sta_state = IEEE80211_STA_AUTHORIZED;
    assert(expedited(&ap, &sta));
    sta.sta.valid_links = 1;
    assert(expedited(&ap, &sta));
    sta.sta.valid_links = 3;
    assert(!expedited(&ap, &sta));
    sta.sta.valid_links = 4;
    assert(!expedited(&ap, &sta));
    sta.sta.valid_links = 1;
    sta.sta.mlo = true;
    assert(!expedited(&ap, &sta));
    sta.sta.mlo = false;
    sta.uploaded = false;
    assert(!expedited(&ap, &sta));
    assert(!expedited(&ap, NULL));
    sta.uploaded = true;
    sta.sdata = NULL;
    assert(!expedited(&ap, &sta));
    sta.sdata = &ap;
    ap.vif.mld = false;
    assert(!expedited(&ap, &sta));
    return 0;
}
'''


def section(text, start, end):
    left = text.index(start)
    return text[left:text.index(end, left)]


def function(text, signature):
    return section(text, signature, '\n}\n') + '\n}\n'


def source(host, backports):
    ap = (host / 'src/ap/ieee802_11.c').read_text()
    auth = (host / 'src/ap/wpa_auth.c').read_text()
    tx = (backports / 'net/mac80211/tx.c').read_text()
    sta = (backports / 'net/mac80211/sta_info.c').read_text()
    offchannel = (backports / 'net/mac80211/offchannel.c').read_text()
    assert ('if (params->no_sta)\n\t\tIEEE80211_SKB_CB(skb)->control.flags |= '
            'IEEE80211_TX_CTRL_NO_STA;' in offchannel)
    assert 'sta->sae_postponed_commit_no_sta = no_sta;' in ap
    assert 'sta->sae_postponed_commit_no_sta) < 0)' in ap
    info = (host / 'src/ap/sta_info.c').read_text()
    code = function(info, 'bool ap_sta_is_mld(')
    code += function(info, 'bool ap_sta_peer_is_mld(')
    code += function(info, 'void ap_sta_restore_wpa_sm(')
    code += function(info, 'int ap_sta_reset_prev_assoc(')
    code += function(auth, 'bool wpa_auth_sta_is_mld(')
    code += function(ap, 'static bool replace_mld_with_slo(')
    assoc = function(ap, 'static void handle_assoc(')
    callback = function(ap, 'static void handle_assoc_cb(')
    code += r'''
static void classify(struct hostapd_data *hapd, struct sta_info *sta,
                     const u8 *pos, int left)
{
'''
    code += section(assoc, 'if (ap_sta_is_mld(hapd, sta))\n\t\tsta->non_mld_peer',
                    '#endif')
    code += r'''
}

static void tx_status(struct hostapd_data *hapd, struct sta_info *sta, bool ok)
{
'''
    code += callback.split('handle_ml:\n')[1]
    code += r'''
static int reply(struct hostapd_data *hapd, struct sta_info *sta, bool no_sta)
{
    assert(sta && no_sta && !ap_sta_peer_is_mld(hapd, sta));
    seen.replies++;
    return 0;
}
#define send_assoc_resp(hapd, sta, dst, no_sta, ...) reply(hapd, sta, no_sta)

static int associate(struct hostapd_data *hapd, struct sta_info *sta,
                     bool no_sta, u16 fc, const u8 *pos, int left,
                     bool ft_ds, bool mld_addrs_not_translated, int policy)
{
    struct wpa_state_machine *prev_wpa_sm = NULL;
    struct mld_info prev_mld_info = {0};
    unsigned prev_assoc_link_id = 0;
    bool reset_prev_assoc = false, replace_slo = false;
    int ubus_resp, resp = WLAN_STATUS_SUCCESS, reply_res = -1;

    classify(hapd, sta, pos, left);
'''
    # Keep both reset sites and the real ubus failure branch in one flow.
    early = 'if (reset_prev_assoc && !replace_slo)'
    policy = 'ubus_resp = hostapd_ubus_handle_event('
    late = 'if (reset_prev_assoc && replace_slo && resp == WLAN_STATUS_SUCCESS)'
    assert (assoc.index(early) < assoc.index(policy) < assoc.index(late) <
            assoc.index('add_associated_sta(hapd, sta, reassoc)'))
    code += section(assoc, 'replace_slo = !ft_ds', '#ifdef CONFIG_IEEE80211R_AP')
    code += r'''
    if (policy < 0)
        return reset_prev_assoc && replace_slo;
    assert(reset_prev_assoc && !sta->wpa_sm);
    sta->wpa_sm = &fresh_sm; /* check_assoc_ies() accepted the new STA */
'''
    code += section(assoc, early, '/* The association of the other link')
    code += section(assoc, policy, '#ifdef CONFIG_IEEE80211R_AP')
    code += '#endif\n'
    code += section(assoc, 'if (resp >= 0)\n\t\treply_res = send_assoc_resp(', '\n\tif (sta)')
    code += section(assoc, '/* After the response,', '/* Its state machine')
    code += r'''
    assert(reply_res == 0);
    return resp;
}

static bool replace(struct hostapd_data *hapd, struct sta_info *sta,
                    bool no_sta, u16 fc, const u8 *pos, int left,
                    bool ft_ds, bool mld_addrs_not_translated)
{
    struct sta_info copy = *sta;
    return associate(hapd, &copy, no_sta, fc, pos, left,
                     ft_ds, mld_addrs_not_translated, -1);
}
'''
    pending = function(tx, 'static bool ieee80211_tx_pending_skb(')
    code += r'''
static struct sta_info *pending(bool processing, bool no_sta)
{
    struct { struct { unsigned flags; } control; } data = {0}, *info = &data;
    enum { IEEE80211_TX_CTRL_NO_STA = 1 };
    struct sta_info *sta;
    info->control.flags = no_sta;
    if (processing) {
'''
    branches = pending.split('sta = info->control.flags & IEEE80211_TX_CTRL_NO_STA ?')
    assert len(branches) == 3
    for branch, end in zip(branches[1:], ['} else {', '}']):
        code += 'sta = info->control.flags & IEEE80211_TX_CTRL_NO_STA ?'
        code += branch[:branch.index(';') + 1] + '\n' + end + '\n'
    code += '    return sta;\n}\n'
    code += 'static bool expedited(struct ieee80211_sub_if_data *sdata, struct sta_info *sta)\n{\n'
    code += section(sta, 'return sta_info_destroy_sync(sta, sta &&', '\n}') + '\n}\n'
    events = (host / 'wpa_supplicant/events.c').read_text()
    code += function(events, 'static int freq_allowed(')
    code += function(events, 'static bool ml_link_missing_scan(')
    code += function(events, 'static bool ml_link_probe_scan(')
    return STUBS + code + CASES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('hostapd', type=Path)
    parser.add_argument('backports', type=Path)
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    if args.sanitize:
        cc += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all']
    with tempfile.TemporaryDirectory(prefix='wifi-mlo-') as directory:
        binary = Path(directory) / 'check'
        subprocess.run([*cc, '-std=gnu11', '-Wall', '-Werror', '-O1', '-g',
                        '-x', 'c', '-', '-o', binary],
                       input=source(args.hostapd, args.backports), text=True, check=True)
        subprocess.run([binary], check=True)
    print('PASS MLD missing link scans, transition to SLO, policy, TX status, NO_STA retry, legacy deletion')


if __name__ == '__main__':
    main()
