// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as fs from 'fs';
import * as ubus from 'ubus';
import * as nl from 'nl80211';
import { vif, overlap } from 'wisp.policy';

const DIR = '/var/run/wisp/';
const CREDENTIAL = DIR + 'credential';
const SUPPLICANT = '/var/run/wpa-supplicant-wisp0.conf';

export function now() {
	return clock(true)[0];
}

export function interface_status(bus, name) {
	return bus.call('network.interface.' + name, 'status') ?? {};
}

// Consult the per-interface EAP result only while waiting for a new link.
// Older supplicants and missing objects leave the normal timeout in force.
export function authentication_error(bus) {
	let status = bus.call('wpa_supplicant.wisp0', 'eapol_status', {});
	if (status?.last_error == 'certificate')
		return 'certificate_failed';
	if (status?.last_error == 'authentication')
		return 'auth_failed';
	return null;
}

export function leases(bus, name) {
	let v4 = interface_status(bus, name), v6 = interface_status(bus, name + '6');
	let a = v4.up && v4['ipv4-address']?.[0];
	let b = v6.up && (filter(v6['ipv6-address'], a => match(a.address, /^[23]/))?.[0] ??
		v6['ipv6-address']?.[0]);
	let link = {
		device: a ? v4.l3_device : b ? v6.l3_device : '',
		ipv4: a?.address ?? '', ipv6: b?.address ?? '',
		conflict: false
	};
	if (name == 'wwan') {
		for (let proto in [v4, v6]) {
			if (!proto.up)
				continue;
			if (proto.l3_device != 'wisp0')
				link.conflict = true;
			let family = proto === v4 ? 'ipv4-address' : 'ipv6-address';
			for (let zone in ['lan', 'guest']) {
				let local = interface_status(bus, zone);
				for (let remote in proto[family]) {
					if (family == 'ipv6-address' && !match(remote.address, /^[23]|^f[cd]/i))
						continue;
					for (let addr in local[family])
						if (overlap(remote, addr))
							link.conflict = true;
				}
			}
		}
	}
	return link;
}

// GET_SCAN reads the kernel cache without triggering a scan. The MLD
// address and the address of the associated link are not interchangeable.
export function station() {
	let c = nl.const, args = { dev: 'wisp0' };
	let station = nl.request(c.NL80211_CMD_GET_STATION, c.NLM_F_DUMP, args)?.[0];
	let links = [];
	if (station)
		for (let row in nl.request(c.NL80211_CMD_GET_SCAN, c.NLM_F_DUMP, args)) {
			let bss = row.bss;
			if (bss?.status == 1)
				push(links, { bssid: bss.bssid, frequency: bss.frequency });
		}
	return { links, signal: station?.sta_info?.signal ?? 0,
		bssid: links[0]?.bssid ?? station?.mac ?? '', frequency: links[0]?.frequency ?? 0 };
}

export function probe(link) {
	if (!link.device || !match(link.device, /^[a-zA-Z0-9_.-]{1,15}$/))
		return 'offline';
	let stream = fs.popen('/usr/libexec/wisp-probe ' + link.device + (link.ipv4 ? ' 4' : ' 6'), 'r');
	if (!stream)
		return 'offline';
	let result = trim(stream.read('all') ?? '');
	stream.close();
	return result in ['online', 'portal'] ? result : 'offline';
}

export function scan_device(bus, radio) {
	let info = bus.call('network.wireless', 'status') ?? {};
	for (let dev in [info[radio], ...values(info)])
		for (let row in dev?.interfaces)
			if (row.ifname && row.config?.mode == 'ap' && fs.stat('/sys/class/net/' + row.ifname))
				return row.ifname;
	if (fs.stat('/sys/class/net/wisp0'))
		return 'wisp0';
	return null;
}

// Void ubus methods return null on success as well as on error.
export function control(bus, object, method, args) {
	bus.call(object, method, args ?? {});
	return ubus.error() == null;
}

function set_data(bus, data) {
	// Instance-level set_data has no automatic network reload. Apply the
	// whole change once and keep the secrets out of the service object.
	if (!control(bus, 'service', 'set_data', { name: 'wisp', instance: 'main', data }))
		return false;
	return control(bus, 'network', 'reload');
}

export function attach(bus, candidate, radios) {
	let n = candidate.n, token = trim(fs.readfile('/proc/sys/kernel/random/uuid') ?? '');
	if (!token)
		return false;
	if (n.encryption != 'none') {
		let file = fs.open(CREDENTIAL + '.new', 'w', 0600);
		let credentials = n.eap ? { eap: n.eap } : { key: n.key };
		let jsondata = sprintf('%J', { token, ...credentials, ssid: n.ssid, encryption: n.encryption });
		if (!file || file.write(jsondata) != length(jsondata) || !file.close() ||
		    !fs.rename(CREDENTIAL + '.new', CREDENTIAL))
			return false;
	} else {
		fs.unlink(CREDENTIAL);
	}
	if (!fs.writefile(DIR + 'active', '1') || !set_data(bus, vif(candidate, radios, token)))
		return false;
	return true;
}

export function detach(bus) {
	if (!fs.stat(DIR + 'active'))
		return true;
	if (!set_data(bus, {}))
		return false;
	for (let path in [CREDENTIAL, CREDENTIAL + '.new', SUPPLICANT, SUPPLICANT + '.prev', DIR + 'active'])
		fs.unlink(path);
	return true;
}

// A DHCP client can be the last user of its Ethernet device. Releasing
// it normally powers the port down, forcing a new autonegotiation even
// when a cable remains connected. Hold a protocol-free netifd reference
// while we suspend it. Never take over an existing interface.
const HOLD = 'wisp_hold';
const CLAIM = DIR + 'carrier';

function hold_carrier(bus, info) {
	let device = info.device;
	if (!device || info.proto != 'dhcp')
		return true;
	let current = interface_status(bus, HOLD);
	if (length(current))
		return current.dynamic && current.proto == 'none' && current.device == device &&
			fs.readfile(CLAIM) == device;
	if (!fs.writefile(CLAIM, device))
		return false;
	if (!control(bus, 'network', 'add_dynamic', { name: HOLD, proto: 'none', auto: true, device })) {
		fs.unlink(CLAIM);
		return false;
	}
	return true;
}

function restore_carrier(bus) {
	let device = fs.readfile(CLAIM);
	if (!device)
		return;
	let current = interface_status(bus, HOLD);
	if (current.dynamic && current.proto == 'none' && current.device == device &&
	    !control(bus, 'network.interface.' + HOLD, 'remove'))
		return;
	fs.unlink(CLAIM);
}

// Explicit wireless selection suppresses the wired default routes, including
// RA routes whose metric is not the UCI interface metric. Restore only
// interfaces suspended here, including after a procd respawn.
export function wired(bus, suspend, hold6) {
	for (let name in ['wan', 'wan6']) {
		let marker = DIR + 'held-' + name;
		if (suspend || (hold6 && name == 'wan6')) {
			let info = interface_status(bus, name);
			if (info.autostart) {
				if (name == 'wan' && !hold_carrier(bus, info))
					return false;
				if (!fs.writefile(marker, '1') ||
				    !control(bus, 'network.interface.' + name, 'down'))
					return false;
			}
		} else if (fs.stat(marker)) {
			if (control(bus, 'network.interface.' + name, 'up'))
				fs.unlink(marker);
		}
	}
	if (!suspend && !fs.stat(DIR + 'held-wan'))
		restore_carrier(bus);
	return true;
}
