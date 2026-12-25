#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Host check for a prepared mt76/mt7996 source directory, using CC_FOR_BUILD.

Run after package/kernel/mt76/prepare with the patched mt7996 directory as
the argument. Exercise the event handler, poll schedule and link byte
accounting and MLO TX status rates with host stubs. Firmware and concurrency are not emulated.
"""

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile


STUB = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <endian.h>

typedef uint8_t u8;
typedef uint16_t u16, __le16;
typedef uint32_t u32, __le32;
typedef uint64_t u64;
#define __packed __attribute__((packed))
#define IEEE80211_NUM_ACS 4
#define DECLARE_FLEX_ARRAY(t, n) struct { struct {} dummy_ ## n; t n[]; }
#define le16_to_cpu le16toh
#define le32_to_cpu le32toh
#define min(a, b) ((a) < (b) ? (a) : (b))
#define container_of(p, t, f) ((t *)((char *)(p) - offsetof(t, f)))
#define READ_ONCE(a) (a)
#define WRITE_ONCE(a, b) ((a) = (b))
#define smp_store_release(p, v) (*(p) = (v))
#define ktime_get() 1234567
#define ktime_to_ms(t) (t)
#define is_mt7996(m) true
#define mt76_npu_device_active(m) ((m)->active)
#define mtk_wed_device_active(p) (*(p))
#define mt7996_mcu_update_tx_rate(...) abort()
#define mt7996_mcu_rx_airtime(...) abort()
#define smp_load_acquire(p) (*(p))
#define time_before(a, b) ((long)((a) - (b)) < 0)
#define HZ 100
#define BIT_ULL(n) (1ULL << (n))
#define BIT(n) (1UL << (n))
#define IEEE80211_MLD_MAX_NUM_LINKS 15
#define rcu_read_lock() ((void)0)
#define rcu_read_unlock() ((void)0)
#define rcu_dereference(p) (p)
#define hweight16(x) __builtin_popcount(x)
#define __ffs(x) __builtin_ctzl(x)
#define NL80211_IFTYPE_STATION 2
#define RATE_INFO_FLAGS_EHT_MCS BIT(7)
struct rate_info { u16 legacy, flags; u8 mcs; };
struct mt7996_vif { int dummy; };
struct ieee80211_vif { u16 type, active_links, valid_links; struct mt7996_vif drv_priv; };
#define for_each_set_bit(i, links, n) \
	for ((i) = 0; (i) < (n); (i)++) if (*(links) & BIT(i))
#define mt7996_sta_link_protected(dev, sta, i) ((sta)->link[i])
enum { NL80211_STA_INFO_TX_BYTES64, NL80211_STA_INFO_RX_BYTES64 };
enum { MT_BAND0, MT_BAND1, MT_BAND2, __MT_MAX_BAND };
static unsigned long jiffies;
static int requests;
static bool fail_poll;
#define mt76_wcid_ptr(d, i) ((i) < 64 ? &(d)->clients[i].wcid : NULL)

enum { UNI_ALL_STA_TXRX_RATE, UNI_ALL_STA_TXRX_ADM_STAT, UNI_ALL_STA_TXRX_MSDU_COUNT,
       UNI_ALL_STA_TXRX_AIR_TIME };
struct mt7996_mcu_rxd { u8 header[36]; };
struct all_sta_trx_rate { __le16 wlan_idx; };
struct mt76_wcid {
	bool sta, sta_disabled, link_valid;
	u8 link_id;
	struct rate_info rate;
	struct { u64 tx_bytes, rx_bytes; u32 tx_packets, rx_packets; } stats;
};
struct mt7996_sta_link {
	struct mt76_wcid wcid;
	bool adm_valid;
	u32 adm_batch;
	u64 adm_tx;
	unsigned long adm_stamp, rate_stamp;
	struct rate_info reported_rate;
	struct mt7996_sta *sta;
	u64 tx_bytes_last, rx_bytes_last, tx_bytes_base, rx_bytes_base;
};
struct mt7996_sta {
	struct mt7996_vif *vif;
	u16 tx_released_links;
	unsigned int deflink_id, tx_failed_base, tx_retries_base, tx_failed_last, tx_retries_last;
	struct mt7996_sta_link *link[IEEE80211_MLD_MAX_NUM_LINKS];
};
struct ieee80211_sta { unsigned int valid_links; struct mt7996_sta *drv_priv; };
struct mt76_phy { unsigned int num_sta; };
struct mt7996_dev {
	struct {
		bool active;
		struct { bool wed; } mmio;
		struct mt76_phy *phys[__MT_MAX_BAND];
	} mt76;
	struct { unsigned requests, replies, peer_rate_updates; u64 sample_ms; bool disabled; unsigned long next; } npu_sta;
	struct mt7996_sta_link clients[64];
};
struct mt7996_phy { struct mt7996_dev *dev; };

static int mt7996_mcu_get_all_sta_info(struct mt7996_phy *phy, u16 tag)
{
	assert(phy && tag == UNI_ALL_STA_TXRX_ADM_STAT);
	requests++;
	return fail_poll ? -1 : 0;
}

struct sk_buff { u8 *data; unsigned len; };

static void skb_pull(struct sk_buff *skb, unsigned size)
{
	assert(skb->len >= size);
	skb->len -= size;
	skb->data += size;
}
'''

TEST = r'''
/* Construct the wire bytes independently of the driver's field offsets.
 * V2 has 25 slots even for a two-link report. A V1 stride would land in
 * the failed-byte vector for slot one instead of the second WCID.
 */
static bool asymmetric;
static void event(struct mt7996_dev *dev, unsigned len, unsigned count, unsigned avail)
{
	unsigned head = sizeof(struct mt7996_mcu_rxd);
	unsigned stride = len == 1312 ? 52 : 36;
	u8 *raw = calloc(head + avail, 1);
	struct sk_buff skb = { .data = raw, .len = head + avail };
	assert(raw);
	u8 *buf = raw + head;
	if (avail >= 16) {
		buf[4] = UNI_ALL_STA_TXRX_ADM_STAT;
		buf[6] = len;
		buf[7] = len >> 8;
		buf[10] = count;
		buf[11] = count >> 8;
		for (unsigned i = 0; i < count && 16 + (i + 1) * stride <= avail; i++) {
			u8 *p = buf + 16 + i * stride;
			u32 tx[] = { htole32(0xfffffff0), htole32(19), htole32(3), htole32(i) };
			u32 rx[] = { htole32(40), htole32(30), htole32(20), htole32(10) };
			u32 failed[] = { htole32(2), htole32(5), htole32(4), 0 };
			p[0] = i == 3 ? 0xff : i + 1;
			if (asymmetric) {
				memset(tx, 0, sizeof(tx));
				tx[0] = htole32(i ? 4000002 : 1026);
			}
			memcpy(p + 4, tx, sizeof(tx));
			memcpy(p + 20, rx, sizeof(rx));
			if (stride == 52)
				memcpy(p + 36, failed, sizeof(failed));
		}
	}
	mt7996_mcu_rx_all_sta_info_event(dev, &skb);
	free(raw);
}

static void test_poll(void)
{
	struct mt7996_dev dev = { .mt76.active = true };
	struct mt7996_phy phy = { .dev = &dev };
	struct mt76_phy idle = {0}, busy = { .num_sta = 1 };

	dev.mt76.phys[0] = &idle;
	mt7996_mac_adm_request(&phy);
	assert(requests == 0);
	dev.mt76.phys[2] = &busy;
	mt7996_mac_adm_request(&phy);
	assert(requests == 1 && dev.npu_sta.requests == 1);
	jiffies = HZ / 2 - 1;
	mt7996_mac_adm_request(&phy);
	assert(requests == 1);
	jiffies++;
	dev.npu_sta.disabled = true;
	mt7996_mac_adm_request(&phy);
	assert(requests == 1);
	dev.npu_sta.disabled = false;
	fail_poll = true;
	mt7996_mac_adm_request(&phy);
	assert(requests == 2 && dev.npu_sta.requests == 1);
	fail_poll = false;
	dev.mt76.mmio.wed = true;
	mt7996_mac_adm_request(&phy);
	assert(requests == 3 && dev.npu_sta.requests == 1);
}

static void test_link_bytes(void)
{
	struct mt7996_dev dev = { .mt76.active = true };
	struct mt7996_sta_link *link = &dev.clients[1];
	struct mt7996_sta peer = { .link[1] = link };
	struct ieee80211_sta sta = { .drv_priv = &peer, .valid_links = BIT(1) };
	u64 tx = 0, rx = 0, filled = 0;

	link->wcid.sta = true;
	mt7996_sta_bytes_init(link);
	mt7996_npu_sta_bytes(&dev, link, &filled, &tx, &rx);
	assert(!filled);
	event(&dev, 1312, 1, 1316);
	event(&dev, 1312, 1, 1316);
	mt7996_npu_sta_bytes(&dev, link, &filled, &tx, &rx);
	assert(filled == 3 && tx == 0xfffffff0ULL - 2 + 19 - 5 && rx == 100);
	mt7996_mac_sta_links_stats_reset(&dev, &sta, BIT(1));
	assert(!link->tx_bytes_base && !link->rx_bytes_base);
	/* mac80211 already charged the removed link's last reported bytes.
	 * When the retained link returns, publish just the later deltas.
	 */
	sta.valid_links = 0;
	mt7996_mac_sta_links_stats_reset(&dev, &sta, BIT(1));
	assert(link->tx_bytes_base == tx && link->rx_bytes_base == rx);
	event(&dev, 1312, 1, 1316);
	mt7996_npu_sta_bytes(&dev, link, &filled, &tx, &rx);
	assert(tx == 0xfffffff0ULL - 2 + 19 - 5 && rx == 100);
	dev.npu_sta.disabled = true;
	filled = 0;
	mt7996_npu_sta_bytes(&dev, link, &filled, &tx, &rx);
	assert(!filled);

	dev.npu_sta.disabled = false;
	mt7996_sta_bytes_init(link);
	assert(!link->adm_valid && !link->tx_bytes_base && !link->rx_bytes_base);
	assert(!link->tx_bytes_last && !link->rx_bytes_last);
	event(&dev, 1312, 1, 1316);
	mt7996_npu_sta_bytes(&dev, link, &filled, &tx, &rx);
	assert(filled == 3 && !tx && !rx);
}

static void test_mlo_rate(void)
{
	struct mt7996_dev dev = { .mt76.active = true };
	struct mt7996_sta_link *a = &dev.clients[1], *b = &dev.clients[2];
	struct ieee80211_vif vif = { .type = NL80211_IFTYPE_STATION,
		.active_links = 6, .valid_links = 6 };
	struct mt7996_sta sta = { .link[1] = a, .link[2] = b, .vif = &vif.drv_priv };

	jiffies = 4 * HZ;
	a->sta = b->sta = &sta;
	a->wcid.sta = b->wcid.sta = true;
	a->wcid.link_valid = b->wcid.link_valid = true;
	a->wcid.link_id = 1;
	b->wcid.link_id = 2;
	a->reported_rate.legacy = 60;
	b->reported_rate.flags = RATE_INFO_FLAGS_EHT_MCS;
	b->reported_rate.mcs = 11;
	a->rate_stamp = b->rate_stamp = jiffies;
	event(&dev, 1312, 2, 1316);
	mt7996_mcu_tx_status_rate(&dev, a);
	assert(a->wcid.rate.legacy == 60 && !a->adm_tx && !b->adm_tx);
	event(&dev, 1312, 2, 1316);
	assert(b->adm_tx == b->wcid.stats.tx_bytes && a->adm_stamp == jiffies);
	mt7996_mcu_tx_status_rate(&dev, a);
	assert(a->wcid.rate.legacy == 60);
	b->adm_tx = 4000000;
	a->adm_tx = 1024;
	mt7996_mcu_tx_status_rate(&dev, a);
	assert(!a->wcid.rate.legacy && a->wcid.rate.mcs == 11);
	assert(a->reported_rate.legacy == 60 && !a->reported_rate.flags);
	assert(dev.npu_sta.peer_rate_updates == 1);
	mt7996_mcu_tx_status_rate(&dev, b);
	assert(b->wcid.rate.mcs == 11 && !b->wcid.rate.legacy);

#define FALLBACK(field, value) do { \
	__typeof__(field) old = field; \
	field = (value); \
	mt7996_mcu_tx_status_rate(&dev, a); \
	assert(a->wcid.rate.legacy == 60 && !a->wcid.rate.flags); \
	field = old; \
} while (0)
	FALLBACK(a->adm_tx, 62501);
	FALLBACK(b->adm_tx, 750000);
	FALLBACK(b->reported_rate.flags, BIT(3));
	FALLBACK(b->rate_stamp, jiffies - HZ - 1);
	FALLBACK(a->rate_stamp, 0);
	FALLBACK(a->adm_stamp, 0);
	FALLBACK(b->adm_stamp, 0);
	FALLBACK(a->adm_batch, 1);
	FALLBACK(dev.npu_sta.replies, 3);
	FALLBACK(dev.mt76.active, false);
	FALLBACK(dev.mt76.mmio.wed, true);
	FALLBACK(dev.npu_sta.disabled, true);
	FALLBACK(vif.type, 3);
	FALLBACK(vif.active_links, 2);
	FALLBACK(vif.valid_links, 7);
	FALLBACK(sta.tx_released_links, 4);
	FALLBACK(sta.link[2], NULL);
	FALLBACK(b->wcid.link_valid, false);
	FALLBACK(b->wcid.sta_disabled, true);
	FALLBACK(a->wcid.link_id, 15);
#undef FALLBACK
	assert(dev.npu_sta.peer_rate_updates == 1);
	/* The legacy slot comes first. No subsequent rate event. */
	asymmetric = true;
	event(&dev, 1312, 2, 1316);
	assert(!a->wcid.rate.legacy && a->wcid.rate.mcs == 11);
	assert(a->reported_rate.legacy == 60 && dev.npu_sta.peer_rate_updates == 2);
	asymmetric = false;
	event(&dev, 1312, 2, 1316);
	assert(a->wcid.rate.legacy == 60 && !a->wcid.rate.flags);
	mt7996_sta_bytes_init(b);
	assert(!b->rate_stamp && !b->adm_stamp && !b->adm_tx && !b->adm_batch);
	assert(!b->reported_rate.flags && !b->wcid.rate.flags);
	mt7996_mcu_tx_status_rate(&dev, a);
	assert(a->wcid.rate.legacy == 60);
}

int main(void)
{
	struct mt7996_dev dev = { .mt76.active = true };
	assert(sizeof(struct all_sta_adm_stat) == 36);
	assert(sizeof(struct all_sta_adm_stat_ext) == 52);
	assert(sizeof(struct mt7996_mcu_all_sta_info_event) == 16);
	for (unsigned i = 1; i <= 40; i++)
		dev.clients[i].wcid.sta = i != 3;

	event(&dev, 1312, 25, 1316);
	assert(dev.npu_sta.replies == 1 && dev.npu_sta.sample_ms == 1234567);
	/* The first report after a WCID is assigned can still contain
	 * bytes from its previous owner. Never charge those to the peer.
	 */
	assert(dev.clients[1].adm_valid && dev.clients[25].adm_valid);
	for (unsigned i = 1; i <= 25; i++) {
		assert(!dev.clients[i].wcid.stats.tx_bytes);
		assert(!dev.clients[i].wcid.stats.rx_bytes);
	}

	event(&dev, 1312, 25, 1316);
	for (unsigned i = 1; i <= 25; i++) {
		struct mt7996_sta_link *link = &dev.clients[i];
		if (i == 3 || i == 4) {
			assert(!link->adm_valid && !link->wcid.stats.rx_bytes);
			continue;
		}
		/* The third AC has more failed than sent bytes. */
		assert(link->adm_valid);
		assert(link->wcid.stats.tx_bytes == 0xfffffff0ULL - 2 + 19 - 5 + i - 1);
		assert(link->wcid.stats.rx_bytes == 100);
	}
	assert(!dev.clients[26].adm_valid);
	event(&dev, 1312, 2, 1316);
	assert(dev.clients[2].wcid.stats.tx_bytes > UINT32_MAX);
	assert(dev.clients[2].wcid.stats.rx_bytes == 200);
	assert(dev.clients[5].wcid.stats.rx_bytes == 100);
	dev.clients[40].adm_valid = true;
	event(&dev, 1452, 40, 1456);
	assert(dev.clients[40].wcid.stats.tx_bytes == 0xfffffff0ULL + 19 + 3 + 39);
	assert(dev.clients[2].wcid.stats.rx_bytes == 300);

	/* Reassign just one WCID. Other clients continue counting. */
	dev.clients[1] = (struct mt7996_sta_link) { .wcid.sta = true };
	event(&dev, 1312, 2, 1316);
	assert(dev.clients[1].adm_valid && !dev.clients[1].wcid.stats.rx_bytes);
	assert(dev.clients[2].wcid.stats.rx_bytes == 400);
	event(&dev, 1312, 2, 1316);
	assert(dev.clients[1].wcid.stats.rx_bytes == 100);
	assert(dev.clients[2].wcid.stats.rx_bytes == 500);

	dev.npu_sta.sample_ms = 0;
	for (unsigned n = 0; n < 1316; n++)
		event(&dev, 1312, 25, n);
	event(&dev, 1312, 26, 1388);
	event(&dev, 1452, 41, 1512);
	event(&dev, 1112, 2, 1520);
	event(&dev, 0, 1, 1024);
	assert(dev.npu_sta.replies == 6 && !dev.npu_sta.sample_ms);
	assert(dev.clients[2].wcid.stats.rx_bytes == 500);

	/* A WED-style V1 report must not affect the NPU clock. */
	dev.mt76.active = false;
	event(&dev, 1452, 1, 1456);
	assert(dev.clients[1].wcid.stats.rx_bytes == 200);
	assert(dev.npu_sta.replies == 6 && !dev.npu_sta.sample_ms);
	/* Extended WED keeps raw TX bytes and bypasses WCID warmup. */
	dev.mt76.active = true;
	dev.mt76.mmio.wed = true;
	u64 tx = dev.clients[1].wcid.stats.tx_bytes;
	event(&dev, 1312, 1, 1316);
	assert(dev.clients[1].wcid.stats.tx_bytes == tx + 0xfffffff0ULL + 19 + 3);
	assert(dev.npu_sta.replies == 6 && !dev.npu_sta.sample_ms);
	test_poll();
	test_link_bytes();
	test_mlo_rate();
	return 0;
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mt7996', type=Path)
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    header = (args.mt7996 / 'mcu.h').read_text()
    code = (args.mt7996 / 'mcu.c').read_text()
    begin = header.index('struct all_sta_adm_stat {')
    end = header.index('struct mt7996_mcu_wed_rro_event {', begin)
    types = header[begin:end]
    def function(unit, signature):
        text = (args.mt7996 / unit).read_text()
        start = text.index(signature)
        return text[start:text.index('\n}\n', start) + 3]

    helpers = ''.join([
        function('mt7996.h', 'static inline bool mt7996_npu_sta_active('),
        function('mt7996.h', 'static inline struct mt7996_sta_link *\nmt7996_sta_link('),
        function('mcu.c', 'static bool\nmt7996_mcu_prefer_data_link('),
        function('mcu.c', 'static void\nmt7996_mcu_tx_status_rate('),
        function('mac.c', 'static void mt7996_mac_adm_request('),
        function('main.c', 'static void mt7996_sta_bytes_init('),
        function('main.c', 'static void\nmt7996_mac_sta_links_stats_reset('),
        function('main.c', 'static void\nmt7996_npu_sta_bytes('),
    ])
    begin = code.index('static u32\nmt7996_mcu_adm_stat_size(')
    end = code.index('\n}\n', code.index('mt7996_mcu_rx_all_sta_info_event(', begin)) + 3
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    if args.sanitize:
        cc.extend(['-fsanitize=address,undefined', '-fno-sanitize-recover=all'])
    with tempfile.TemporaryDirectory(prefix='mt7996-adm-') as directory:
        program = Path(directory) / 'check'
        subprocess.run([*cc, '-std=gnu11', '-O1', '-g', '-x', 'c', '-', '-o', program],
                       input=STUB + types + helpers + code[begin:end] + TEST, text=True, check=True)
        subprocess.run([program], check=True)
    print('PASS MT7996 ADM V1/V2, 64-bit totals, errors, batch clock, polling, link reuse and MLO TX status')


if __name__ == '__main__':
    main()
