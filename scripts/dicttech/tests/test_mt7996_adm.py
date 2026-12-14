#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Host check for a prepared mt76/mt7996 source directory, using CC_FOR_BUILD.

Run after package/kernel/mt76/prepare with the patched mt7996 directory as
the argument. This exercises the actual event handler with a minimal driver
stub. It does not emulate firmware, concurrency or station lifetimes.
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
#define mt76_npu_device_active(m) (*(m))
#define mt7996_mcu_update_tx_gi(a, b) 0
#define dev_err(...) abort()
#define mt76_wcid_ptr(d, i) ((i) < 64 ? &(d)->clients[i].wcid : NULL)

enum { UNI_ALL_STA_TXRX_RATE, UNI_ALL_STA_TXRX_ADM_STAT, UNI_ALL_STA_TXRX_MSDU_COUNT };
struct mt7996_mcu_rxd { u8 header[36]; };
struct all_sta_trx_rate { __le16 wlan_idx; };
struct mt76_wcid {
	bool sta;
	struct { u64 tx_bytes, rx_bytes; u32 tx_packets, rx_packets; } stats;
};
struct mt7996_sta_link { struct mt76_wcid wcid; bool adm_valid; };
struct mt7996_dev {
	bool mt76;
	struct { unsigned replies; u64 sample_ms; } npu_sta;
	struct mt7996_sta_link clients[64];
};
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
			memcpy(p + 4, tx, sizeof(tx));
			memcpy(p + 20, rx, sizeof(rx));
			if (stride == 52)
				memcpy(p + 36, failed, sizeof(failed));
		}
	}
	mt7996_mcu_rx_all_sta_info_event(dev, &skb);
	free(raw);
}

int main(void)
{
	struct mt7996_dev dev = { .mt76 = true };
	assert(sizeof(struct mt7996_sta_adm) == 36);
	assert(sizeof(struct mt7996_sta_adm_v2) == 52);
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
	dev.mt76 = false;
	event(&dev, 1452, 1, 1456);
	assert(dev.clients[1].wcid.stats.rx_bytes == 200);
	assert(dev.npu_sta.replies == 6 && !dev.npu_sta.sample_ms);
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
    begin = header.index('struct mt7996_sta_adm {')
    end = header.index('struct mt7996_mcu_wed_rro_event {', begin)
    types = header[begin:end]
    begin = code.index('#define MT7996_ADM_LEN_V1')
    end = code.index('\n}\n', code.index('mt7996_mcu_rx_all_sta_info_event(', begin)) + 3
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    if args.sanitize:
        cc.extend(['-fsanitize=address,undefined', '-fno-sanitize-recover=all'])
    with tempfile.TemporaryDirectory(prefix='mt7996-adm-') as directory:
        program = Path(directory) / 'check'
        subprocess.run([*cc, '-std=gnu11', '-O1', '-g', '-x', 'c', '-', '-o', program],
                       input=STUB + types + code[begin:end] + TEST, text=True, check=True)
        subprocess.run([program], check=True)
    print('PASS MT7996 ADM V1/V2, station stride, 64-bit totals, errors and batch clock')


if __name__ == '__main__':
    main()
