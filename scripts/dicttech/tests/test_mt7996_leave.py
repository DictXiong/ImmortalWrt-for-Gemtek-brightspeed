#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Exercise the managed STA teardown callbacks from a prepared mt76 tree."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

STUB = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>

#define BIT(n) (1U << (n))
#define container_of(p,t,f) ((t *)((char *)(p) - offsetof(t,f)))
#define IEEE80211_STYPE_DISASSOC 0xa0
#define IEEE80211_STYPE_DEAUTH 0xc0
#define NL80211_IFTYPE_STATION 2
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,y) ((x)=(y))
#define MT_TX_STATUS_SKB_TIMEOUT 25
typedef unsigned short u16;
typedef unsigned char u8;
#define HZ 100
#define IEEE80211_MLD_MAX_NUM_LINKS 15
#define RATE_INFO_FLAGS_EHT_MCS BIT(7)
#define hweight16(x) __builtin_popcount(x)
#define __ffs(x) __builtin_ctzl(x)
static unsigned long jiffies = 500;
static int blocked = -1;
static u16 usable = 6;
#define IEEE80211_NUM_ACS 4
#define mt7996_sta_tx_usable_links(msta, active) (usable & (active))
#define for_each_set_bit(i, bits, n) \
	for (i = 0; i < (n); i++) if (*(bits) & BIT(i))
#define mt7996_sta_link(sta,id) ((sta)->links[id])
#define mt7996_sta_tx_enabled_link_get(sta,id,ac) ((id) == blocked ? 15 : (id))
#define mt7996_hw_dev(hw) ((hw)->dev)
#define mt7996_npu_sta_active(dev) ((dev)->active)
#define ieee80211_vif_is_mld(vif) ((vif)->mlo)
#define mt76_tx_skb_cb(skb) (skb)
struct sk_buff { unsigned flags; };
struct mt76_wcid { bool sta, sta_disabled, link_valid; u8 hw_key_idx; };
struct mt7996_vif { bool leave_done, leave_pending, leave_acked; u16 quiet_links; };
struct mt7996_sta {
	struct mt7996_vif *vif;
	struct mt7996_sta_link *links[16];
	u16 tx_released_links, peer_mld_links;
	struct { bool valid; } neg_ttlm;
};
struct mt7996_sta_link {
	struct mt76_wcid wcid;
	struct mt7996_sta *sta;
	struct { u16 legacy, flags; } reported_rate;
	unsigned long rate_stamp;
};
struct ieee80211_vif { int type; bool mlo; u16 active_links, valid_links; struct mt7996_vif drv_priv[1]; };
struct ieee80211_prep_tx_info { bool was_assoc; int subtype; };
struct mt7996_dev {
	bool active;
	struct { int status_lock; } mt76;
	struct { int leave_requests, leave_waits, leave_timeouts, leave_acks; } npu_sta;
};
struct ieee80211_hw { struct mt7996_dev *dev; };
static int held;
#define spin_lock_bh(lock) assert(!held++)
#define spin_unlock_bh(lock) assert(!--held)
#define reinit_completion(v) (*(v) = false)
#define complete(v) (*(v) = true)
#define completion_done(v) (*(v))
static void (*deliver)(void);
static int wait_for_completion_timeout(bool *done, unsigned long bound)
{
	assert(!held && bound == MT_TX_STATUS_SKB_TIMEOUT);
	if (deliver)
		deliver();
	return *done;
}
'''

TEST = r'''
static struct ieee80211_vif vif = { .type = 2, .mlo = true };
static struct mt7996_sta sta = { .vif = vif.drv_priv };
static struct mt7996_sta_link link = { .wcid.sta = true, .sta = &sta };
static struct sk_buff skb = { .flags = MT_TX_CB_MGD_DISCONNECT };
static void success(void)
{
	mt7996_mac_leave_status(&link.wcid, &skb, true);
}
static void test_choice(void)
{
	struct mt7996_sta_link peer = { .wcid.sta = true };
	link.wcid.link_valid = peer.wcid.link_valid = true;
	sta.links[1] = &peer;
	sta.links[2] = &link;
	vif.active_links = vif.valid_links = 6;
	link.rate_stamp = peer.rate_stamp = jiffies;
	link.reported_rate.legacy = 60;
	peer.reported_rate.flags = RATE_INFO_FLAGS_EHT_MCS;
	assert(mt7996_mgd_leave_link(&sta, &vif, 2, 2) == 1);
	assert(mt7996_mgd_leave_link(&sta, &vif, 1, 2) == 1);
	assert(mt7996_mgd_leave_link(&sta, &vif, 15, 2) == 15);
#define KEEP(field, val) do { \
	__typeof__(field) saved = field; \
	field = (val); \
	assert(mt7996_mgd_leave_link(&sta, &vif, 2, 2) == 2); \
	field = saved; \
} while (0)
	KEEP(link.reported_rate.legacy, 0);
	KEEP(link.rate_stamp, 0);
	KEEP(peer.reported_rate.flags, 0);
	KEEP(peer.rate_stamp, jiffies - HZ - 1);
	KEEP(peer.wcid.sta_disabled, true);
	KEEP(peer.wcid.link_valid, false);
	KEEP(sta.links[1], NULL);
	KEEP(sta.neg_ttlm.valid, true);
	KEEP(sta.tx_released_links, 2);
	KEEP(vif.active_links, 4);
	KEEP(vif.valid_links, 7);
	KEEP(vif.drv_priv->quiet_links, 2);
	KEEP(blocked, 1);
#undef KEEP
	assert(!mt7996_mgd_auto_link(&sta, &vif, 0));
	sta.peer_mld_links = 2;
	assert(mt7996_mgd_auto_link(&sta, &vif, 0));
	sta.peer_mld_links = 6;
	assert(mt7996_mgd_auto_link(&sta, &vif, 0));
	assert(!mt7996_mgd_auto_link(&sta, &vif, 4));
#define DENY(field, val) do { \
	__typeof__(field) saved = field; \
	field = (val); \
	assert(!mt7996_mgd_auto_link(&sta, &vif, 0)); \
	field = saved; \
} while (0)
	DENY(usable, 2);
	DENY(sta.peer_mld_links, 7);
	DENY(vif.type, 3);
	DENY(vif.active_links, 2);
	DENY(vif.valid_links, 7);
	DENY(sta.neg_ttlm.valid, true);
	DENY(vif.drv_priv->quiet_links, 2);
	DENY(sta.links[1], NULL);
	DENY(link.wcid.sta, false);
	DENY(peer.wcid.sta_disabled, true);
	DENY(link.wcid.hw_key_idx, (u8)-1);
	DENY(peer.wcid.hw_key_idx, (u8)-1);
#undef DENY
	sta.links[1] = NULL;
}
int main(void)
{
	test_choice();
	struct mt7996_dev dev = {};
	struct ieee80211_hw hw = { .dev = &dev };
	struct ieee80211_prep_tx_info p = { .was_assoc = true, .subtype = IEEE80211_STYPE_DEAUTH };
	struct sk_buff data = { .flags = BIT(0) | BIT(1) };
	struct mt7996_vif *v = vif.drv_priv;
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	dev.active = true;
	vif.mlo = false;
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	vif.mlo = true;
	vif.type = 3;
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	vif.type = 2;
	p.was_assoc = false;
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	p.was_assoc = true;
	p.subtype = 0;
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	assert(!dev.npu_sta.leave_requests && !v->leave_pending);

	p.subtype = IEEE80211_STYPE_DEAUTH;
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	assert(v->leave_pending && !v->leave_done);
	mt7996_mac_leave_status(&link.wcid, &data, true);
	link.wcid.sta = false;
	success();
	link.wcid.sta = true;
	assert(!v->leave_done);
	deliver = success;
	mt7996_mgd_complete_tx(&hw, &vif, &p);
	assert(!v->leave_pending && dev.npu_sta.leave_acks == 1);

	p.subtype = IEEE80211_STYPE_DISASSOC;
	deliver = NULL;
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	assert(!v->leave_done && !v->leave_acked);
	mt7996_mac_leave_status(&link.wcid, &skb, false);
	mt7996_mgd_complete_tx(&hw, &vif, &p);
	assert(!v->leave_pending && !dev.npu_sta.leave_timeouts);
	mt7996_mgd_prepare_tx(&hw, &vif, &p);
	mt7996_mgd_complete_tx(&hw, &vif, &p);
	success();
	assert(!v->leave_done && !v->leave_pending);
	assert(dev.npu_sta.leave_requests == 3 && dev.npu_sta.leave_waits == 2);
	assert(dev.npu_sta.leave_acks == 1 && dev.npu_sta.leave_timeouts == 1);
	assert(!held);
}
'''

def main(tree):
    main_c = (tree / "mt7996/main.c").read_text()
    mac_c = (tree / "mt7996/mac.c").read_text()
    defs = (tree / "mt76.h").read_text().splitlines()
    flag, = [line for line in defs if line.startswith("#define MT_TX_CB_MGD_DISCONNECT")]
    hooks = main_c[main_c.index("static bool\nmt7996_mgd_leaving("):
                   main_c.index("static void mt7996_tx(")]
    status = mac_c[mac_c.index("static void\nmt7996_mac_leave_status("):
                   mac_c.index("static bool\nmt7996_mac_add_txs_skb(")]
    start = mac_c.index("static bool\nmt7996_mgd_auto_link(")
    hooks += mac_c[start:mac_c.index("\n}\n", start) + 3]
    for name in ("mgd_prepare_tx", "mgd_complete_tx"):
        assert f".{name} = mt7996_{name}," in main_c
    assert "mt7996_mac_leave_status(wcid, skb," in mac_c
    assert "leaving && pid >= MT_PACKET_ID_FIRST" in mac_c
    assert "mt76_tx_skb_cb(tx_info->skb)->flags |= MT_TX_CB_MGD_DISCONNECT;" in mac_c
    cc = shlex.split(os.environ.get("CC_FOR_BUILD", "cc"))
    with tempfile.TemporaryDirectory() as directory:
        program = Path(directory) / "test"
        subprocess.run([*cc, "-std=gnu11", "-fsanitize=address,undefined",
                        "-fno-sanitize-recover=all", "-x", "c", "-", "-o", program],
                       input=STUB + flag + "\n" + hooks + status + TEST, text=True, check=True)
        subprocess.run([program], check=True)
    print("PASS MT7996 MLO leave link choice, status selection, ACK, no ACK, timeout and late status")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
