#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Exercise hardware A-MSDU setup in a prepared mt76 source tree."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

STUB = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
typedef uint8_t u8;
enum { NL80211_IFTYPE_STATION, NL80211_IFTYPE_MESH_POINT, NL80211_IFTYPE_AP,
       NL80211_IFTYPE_MONITOR };
enum { STA_REC_HW_AMSDU = 91, IEEE80211_MAX_MPDU_LEN_VHT_11454 = 11454,
       IEEE80211_MAX_MPDU_LEN_VHT_7991 = 7991, IEEE80211_MAX_MPDU_LEN_HT_7935 = 7935 };
enum { IEEE80211_VHT_CAP_MAX_MPDU_LENGTH_3895, IEEE80211_VHT_CAP_MAX_MPDU_LENGTH_7991,
       IEEE80211_VHT_CAP_MAX_MPDU_LENGTH_11454 };
struct mt7996_dev;
struct sk_buff;
struct ieee80211_vif { int type; };
struct ieee80211_sta { int max_amsdu_subframes; };
struct ieee80211_link_sta {
    struct ieee80211_sta *sta;
    struct { int max_amsdu_len; } agg;
    struct { bool has_eht; } eht_cap;
};
struct mt7996_sta_link { struct { bool amsdu; } wcid; };
struct sta_rec_amsdu { int max_amsdu_num, max_mpdu_size; bool amsdu_en; };
static bool ap_eht_tx_amsdu;
static struct sta_rec_amsdu entry;
static int count;
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (a) : (b))
static struct tlv *mt76_connac_mcu_add_tlv(struct sk_buff *skb, int tag, int len) {
    assert(tag == STA_REC_HW_AMSDU && len == sizeof(entry));
    ++count;
    return (struct tlv *)&entry;
}
"""
TEST = r"""
static void check(int type, bool eht, bool enable, int max_len, int cap, int result)
{
    struct ieee80211_vif vif = { .type = type };
    struct ieee80211_sta sta = { .max_amsdu_subframes = cap };
    struct ieee80211_link_sta link = {
        .sta = &sta, .agg.max_amsdu_len = max_len, .eht_cap.has_eht = eht
    };
    struct mt7996_sta_link peer = { 0 };

    count = 0;
    entry = (struct sta_rec_amsdu) { 0 };
    ap_eht_tx_amsdu = enable;
    mt7996_mcu_sta_amsdu_tlv(0, 0, &vif, &link, &peer);
    assert(count == !!result && peer.wcid.amsdu == !!result);
    assert(entry.amsdu_en == !!result && entry.max_amsdu_num == result);
    if (result)
        assert(entry.max_mpdu_size == (max_len == 11454 ? 2 : max_len >= 7935 ? 1 : 0));
}
int main(void) {
    check(NL80211_IFTYPE_AP, true, false, 11454, 0, 0);
    check(NL80211_IFTYPE_AP, true, false, 7991, 8, 0);
    check(NL80211_IFTYPE_AP, true, true, 11454, 0, 31);
    check(NL80211_IFTYPE_AP, true, true, 7991, 8, 8);
    check(NL80211_IFTYPE_AP, false, false, 7935, 8, 8);
    check(NL80211_IFTYPE_STATION, true, false, 11454, 63, 31);
    check(NL80211_IFTYPE_MESH_POINT, true, false, 3895, 2, 2);
    check(NL80211_IFTYPE_MONITOR, true, true, 11454, 0, 0);
    check(NL80211_IFTYPE_AP, true, true, 0, 0, 0);
}
"""


def main():
    text = (Path(sys.argv[1]) / 'mt7996/mcu.c').read_text()
    start = text.index('static void\nmt7996_mcu_sta_amsdu_tlv(')
    end = text.index('\n}', start) + 2
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    with tempfile.TemporaryDirectory(prefix='mt7996-ap-amsdu-') as tmp:
        exe = Path(tmp) / 'test'
        subprocess.run([*cc, '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe],
                       input=STUB + text[start:end] + TEST, text=True, check=True)
        subprocess.run([exe], cwd=tmp, check=True)


if __name__ == '__main__':
    main()
