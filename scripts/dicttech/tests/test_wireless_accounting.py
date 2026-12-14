#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Exercise the installed Airoha collector with synthetic nl80211 records."""
import pathlib
import subprocess
import sys


def verify(rootfs):
    script = rootfs / 'usr/libexec/airoha-wifi.uc'
    functions, entry, _ = script.read_text().partition('let only_counts =')
    if not entry:
        raise ValueError('Airoha collector entry point not found')

    # No netlink request, radio or device state is needed. Keep the exact
    # per-station and per-link record order used by NL80211_CMD_GET_STATION.
    tests = r'''
function check(ok, msg) {
	if (!ok)
		die(msg + '\n');
}
let ap = nl.const.NL80211_IFTYPE_AP;
let devices = [
	{ dev: 'ap0', iftype: ap, mlo_links: [
		{ link_id: 8, wiphy_freq: 2412 },
		{ link_id: 3, wiphy_freq: 5220 },
		{ link_id: 5, wiphy_freq: 6455 }
	] },
	{ dev: 'ap1', iftype: ap, wiphy_freq: 2437 },
	{ dev: 'upstream', iftype: nl.const.NL80211_IFTYPE_STATION, wiphy_freq: 5220 }
];
let base = 4294967296;
let calls = 0;
function sample(n, before, dt, birth, tick) {
	calls = 0;
	let result = collect(devices, dev => {
		calls++;
		check(dev != 'upstream', 'STA interface queried');
		if (dev == 'ap1')
			return [{ mac: 'A', sta_info: { tx_bytes64: base + 500 * n, rx_bytes64: 50 * n } }];
		return [
			{ mac: 'B', mld_addr: 'B', mlo_link_id: 3, sta_info: {
				assoc_at_boottime: 1234, tx_bytes64: 2 * base + 3000000 * n, rx_bytes64: 300000 * n } },
			{ mac: 'B', mlo_links: [{ link_id: 3, sta_info: {
				tx_bytes64: base + 1000000 * n, rx_bytes64: 200000 * n, signal: -50 } }] },
			{ mac: 'B', mlo_links: [{ link_id: 5, sta_info: {
				tx_bytes64: base + 2000000 * n, rx_bytes64: 100000 * n, signal: -47 } }] },
			{ mac: 'C', mlo_link_id: 3, sta_info: {
				assoc_at_boottime: birth, tx_bytes64: 500000 * n, rx_bytes64: 300000 * n, tx_retries: 3 } },
			{ mac: 'D', mld_addr: 'D', mlo_link_id: 3, sta_info: { tx_bytes64: base, rx_bytes64: base } }
		];
	}, before?.counters, dt, tick == null ? null : () => tick);
	check(calls == 2, 'one dump per AP');
	return result;
}
let initial = sample(1, null, 0, 11);
let next = sample(2, initial, 2.0, 11);
let bands = {};
for (let b in next.bands)
	bands[b.band] = b;
check(initial.bands[0].tx_mbps == null, 'first sample must be unknown');
check(length(next.counters) == 4, 'no duplicate MLD or unassigned total');
check(bands[0].tx_bytes_raw == base + 1000, '64-bit SLO');
check(bands[1].stations == 2 && bands[1].tx_bytes_raw == base + 3000000, '5 GHz totals');
check(bands[1].tx_mbps == 6 && bands[1].rx_mbps == 2, '5 GHz rate');
check(bands[2].tx_mbps == 8 && bands[2].rx_mbps == 0.4, '6 GHz rate');
check(bands[1].avg_signal == -50 && bands[2].min_signal == -47, 'missing RF data');
check(next.counts[1].count == 2 && next.counts[1].tx_retries == 3, 'shared counts');
let read_clock = require('airoha.sta_clock');
check(type(read_clock) == 'function' && read_clock('../other') == null, 'optional station clock');
let batched = sample(1, null, 0, 11, 5000);
for (let b in sample(2, batched, 2.5, 11, 7000).bands)
	if (b.band == 1)
		check(b.tx_mbps == 6 && b.rx_mbps == 2, 'use time between byte batches');
for (let tick in [5000, 4900, 36000])
	for (let b in sample(2, batched, 2.5, 11, tick).bands)
		check(b.tx_mbps == null && b.rx_mbps == null, 'invalid batch duration');
for (let b in sample(2, batched, 2.0, 11).bands)
	if (b.band == 1)
		check(b.tx_mbps == 6 && b.rx_mbps == 2, 'fallback to sample time');
let changed = sample(3, next, 2.0, 12);
for (let b in changed.bands)
	if (b.band == 1)
		check(b.tx_mbps == 4 && b.rx_mbps == 0.8, 'reassociation');
for (let b in sample(0, next, 2.0, 11).bands)
	check(b.tx_mbps == null && b.rx_mbps == null, 'counter reset');
for (let b in sample(3, next, 0, 11).bands)
	check(b.tx_mbps == null && b.rx_mbps == null, 'expired sample');
print('PASS Airoha station counters, MLO, bands, reassociation and wrap guards\n');
'''
    subprocess.run(['qemu-aarch64', '-L', str(rootfs), str(rootfs / 'usr/bin/ucode'),
                    '-L', str(rootfs / 'usr/lib/ucode/*.so'),
                    '-L', str(rootfs / 'usr/share/ucode'), '-'],
                   input=functions + tests, text=True, check=True)


if __name__ == '__main__':
    verify(pathlib.Path(sys.argv[1]).resolve())
