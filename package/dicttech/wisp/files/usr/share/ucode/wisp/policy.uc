// SPDX-License-Identifier: GPL-2.0-only
'use strict';

// Keep policy independent of procd, clocks and UCI so failures and retries
// are deterministic even when LAN management survives an uplink switch.
export function wanted(catalog) {
	return catalog.enabled && !catalog.paused && (!!catalog.selected || catalog.mode != 'wired');
}

export function force_wifi(catalog) {
	return wanted(catalog) && (!!catalog.selected || catalog.mode == 'wireless');
}

// Association can take longer than DHCP on busy multi-BSS radios.
// Give association and the first lease separate deadlines. When a link
// flaps it can briefly get a new lease between polls. The kernel counter
// covers these short drops, and only a stable minute clears the penalty.
export function progress(active, time, carrier, drops, ready) {
	if (carrier && !active.carrier) {
		active.carrier = true;
		active.associated = time;
		active.drops = drops;
	}
	if (active.carrier && drops > active.drops) {
		active.failures = (time - (active.last_drop ?? 0) < 60 ? (active.failures ?? 0) : 0) +
			(drops - active.drops);
		active.drops = drops;
		active.last_drop = time;
		if (active.failures >= 3)
			return 'unstable';
	}
	if (ready) {
		active.lost = null;
		return '';
	}
	if (active.connected) {
		active.lost = active.lost ?? time;
		return time - active.lost >= 15 ? 'unstable' : '';
	}
	if (!active.carrier)
		return time - active.since >= 42 ? 'timeout' : '';
	return time - active.associated >= 28 ? (carrier ? 'no_address' : 'unstable') : '';
}

export function eligible(catalog) {
	if (!wanted(catalog))
		return [];
	return filter(catalog.networks, n => !n.disabled &&
		(catalog.selected ? n.id == catalog.selected : n.auto_connect));
}

function matches(n, band, cell) {
	if (cell.band != band || n.ssid != cell.ssid ||
	    (n.bssid && lc(n.bssid) != lc(cell.bssid)))
		return false;
	if (n.encryption == cell.encryption)
		return true;
	// SAE must never be downgraded to a WPA2-only or open network.
	if (cell.encryption == 'wpa3-mixed')
		return n.encryption in ['wpa2', 'wpa3'];
	if (n.encryption == 'wpa3-mixed')
		return cell.encryption in ['wpa2', 'wpa3'];
	if (cell.encryption == 'sae-mixed')
		return n.encryption in ['sae', 'psk2'];
	return n.encryption == 'sae-mixed' && cell.encryption in ['sae', 'psk2'];
}

export function fingerprint(n) {
	// Compared only in memory. Excluding priority and auto_connect lets a
	// local edit to another preference leave a working link untouched.
	return sprintf('%J', [n.id, n.ssid, n.encryption, n.key, n.eap, n.bssid, n.bands, n.mlo, n.hidden]);
}

export function choose(catalog, radios, cells, blocked) {
	let options = [];
	for (let n in eligible(catalog)) {
		let seen = false;
		for (let i, band in n.bands) {
			if (!radios[band] || (n.mlo && (!radios['5g'] || !radios['6g'])))
				continue;
			let id = n.id + '/' + (n.mlo ? 'mlo' : band);
			if (blocked[id])
				continue;
			let signal = -128;
			for (let cell in cells)
				if (matches(n, band, cell) && cell.signal > signal)
					signal = cell.signal;
			// A hidden SSID has to be probed by the supplicant. A manual
			// selection may also be absent from a passive scan.
			if (signal == -128 && !n.hidden && !catalog.selected)
				continue;
			if (n.mlo && seen)
				continue;
			push(options, { n, id, band, rank: i, signal });
			seen = true;
		}
	}
	sort(options, (a, b) => b.n.priority - a.n.priority ||
		a.rank - b.rank || b.signal - a.signal || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
	return options[0];
}

export function vif(candidate, radios, token) {
	let n = candidate.n;
	let bands = n.mlo ? n.bands : [candidate.band];
	let devices = map(bands, b => radios[b].name);
	let config = {
		mode: 'sta', ifname: 'wisp0', ssid: n.ssid, encryption: n.encryption,
		// netifd keeps one hotplug target per device. Both DHCP
		// clients follow this protocol-free parent independently.
		network: ['wisp_link'], beacon_prot: n.encryption in ['sae', 'wpa3'] ? 1 : 0,
		mlo: n.mlo, '.wisp_bands': bands, '.wisp_hidden': !!n.hidden,
		radios: filter(map(bands, b => radios[b].index), i => i != null)
	};
	if (n.bssid)
		config.bssid = n.bssid;
	if (n.encryption != 'none')
		config['.wisp_token'] = token;
	// netifd accepts a group of per-radio VIFs from service.get_data.
	return { 'wifi-iface': { [devices[0]]: { wisp_uplink: { device: devices, config } } } };
}

export function overlap(a, b) {
	let x = iptoarr(a.address), y = iptoarr(b.address);
	if (!x || !y || length(x) != length(y))
		return false;
	let bits = min(+a.mask, +b.mask);
	for (let i = 0; i < length(x) && bits > 0; i++, bits -= 8)
		if ((x[i] ^ y[i]) >> max(8 - bits, 0))
			return false;
	return true;
}
