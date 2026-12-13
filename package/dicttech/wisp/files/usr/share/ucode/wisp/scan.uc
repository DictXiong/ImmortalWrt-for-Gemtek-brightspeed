// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as nl from 'nl80211';

// Interpret only authentication methods we can actually configure.
// A privacy bit without a valid RSN element must never appear as open.
function rsn(bytes) {
	if (length(bytes) < 12 || substr(bytes, 0, 2) != '\x01\x00')
		return 'unsupported';
	let count = ord(bytes, 6) + (ord(bytes, 7) << 8);
	let pos = 8 + 4 * count;
	if (count == 0 || pos + 2 > length(bytes))
		return 'unsupported';
	let psk = false, sae = false, eap = false, sha256 = false;
	count = ord(bytes, pos) + (ord(bytes, pos + 1) << 8);
	pos += 2;
	if (pos + 4 * count > length(bytes))
		return 'unsupported';
	for (let i = 0; i < count; i++, pos += 4) {
		if (substr(bytes, pos, 3) != '\x00\x0f\xac')
			continue;
		let akm = ord(bytes, pos + 3);
		if (akm == 1)
			eap = true;
		if (akm == 5)
			sha256 = true;
		if (akm in [2, 4, 6])
			psk = true;
		if (akm in [8, 9, 24, 25])
			sae = true;
	}
	// Require management frame protection capability for WPA3 Enterprise.
	// Do not label a Suite B-only or ambiguous personal/enterprise BSS.
	if (eap || sha256) {
		if (psk || sae)
			return 'unsupported';
		if (sha256 && length(bytes) >= pos + 2 && (ord(bytes, pos) & 0x80))
			return eap ? 'wpa3-mixed' : 'wpa3';
		return eap ? 'wpa2' : 'unsupported';
	}
	return sae ? (psk ? 'sae-mixed' : 'sae') : (psk ? 'psk2' : 'unsupported');
}

export function decode(bss) {
	if (!(bss.capability & 1) || !bss.bssid || bss.seen_ms_ago > 30000)
		return null;
	let freq = bss.frequency;
	let band = freq >= 5955 && freq <= 7115 ? '6g' :
		freq >= 5000 && freq <= 5895 ? '5g' :
		freq >= 2412 && freq <= 2484 ? '2g' : null;
	if (!band)
		return null;
	let channel = freq == 2484 ? 14 :
		int((freq - (band == '6g' ? 5950 : band == '5g' ? 5000 : 2407)) / 5);
	let encryption = bss.capability & 16 ? 'unsupported' : 'none', ssid = '';
	for (let ie in bss.information_elements) {
		if (ie.type == 0)
			ssid = ie.data;
		if (ie.type == 48)
			encryption = rsn(ie.data);
	}
	if (!ssid || length(ssid) > 32 || match(ssid, /[[:cntrl:]]/) || index(ssid, '\x00') >= 0)
		return null;
	if (band == '6g' && !(encryption in ['sae', 'wpa3']))
		encryption = 'unsupported';
	return { ssid, bssid: lc(bss.bssid), signal: int((bss.signal_mbm ?? -12700) / 100),
		frequency: freq, band, channel, encryption };
}

export function survey(dev) {
	let c = nl.const, cmds = [c.NL80211_CMD_NEW_SCAN_RESULTS, c.NL80211_CMD_SCAN_ABORTED];
	// Drain old events before starting. Match the interface, as the
	// supplicant and the AP may also be scanning on this wiphy.
	while (nl.waitfor(cmds, 0)) {}
	nl.error();
	nl.request(c.NL80211_CMD_TRIGGER_SCAN, 0, { dev, scan_flags: 4, scan_ssids: [''] });
	if (nl.error())
		return { ok: false, error: 'radio_busy' };
	let until = clock(true)[0] + 16;
	while (clock(true)[0] < until) {
		let event = nl.waitfor(cmds, (until - clock(true)[0]) * 1000);
		if (!event)
			break;
		if (event.msg?.dev != dev)
			continue;
		if (event.cmd == c.NL80211_CMD_SCAN_ABORTED)
			break;
		let rows = nl.request(c.NL80211_CMD_GET_SCAN, c.NLM_F_DUMP, { dev });
		if (type(rows) != 'array' || nl.error())
			break;
		let results = [];
		for (let row in rows) {
			let cell = decode(row.bss);
			if (cell)
				push(results, cell);
		}
		sort(results, (a,b) => b.signal - a.signal);
		return { ok: true, results: slice(results, 0, 512) };
	}
	return { ok: false, error: 'scan_failed' };
}
