// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as fs from 'fs';
import * as ubus from 'ubus';
import * as uci from 'uci';
import * as rtnl from 'rtnl';
import * as uloop from 'uloop';
import * as resolv from 'resolv';
import { collect, enabled, interfaces } from './hints.uc';

const state = '/var/run/client-hints/';
const settings = uci.cursor().get_all('client_hints', 'main') ?? {};
const network = settings.network ?? 'lan';
const interval = max(10, min(300, int(settings.interval ?? '30')));
const vendors = {};

if (!enabled(settings.enabled) || !match(network, /^[a-zA-Z0-9_]{1,32}$/))
	exit(0);

function wireless_interfaces(runtime) {
	let rows = [];
	uci.cursor().foreach('wireless', 'wifi-iface', row => { push(rows, row); });
	return interfaces(network, rows, runtime);
}

// Retain only prefixes currently needed. Do not identify locally administered
// addresses by vendor. Prefer a more specific MA-S or MA-M over an OUI.
function add_vendors(hosts) {
	let missing = {}, wanted = {};
	for (let id, row in hosts) {
		if (row.name || !match(id, /^.[048c]/)) continue;
		let key = substr(uc(replace(id, /:/g, '')), 0, 9);
		if (!(key in vendors)) {
			missing[key] = true;
			for (let bits in [6, 7, 9])
				wanted[substr(key, 0, bits)] = null;
		}
	}
	if (length(missing)) {
		let db = fs.open('/usr/share/arp-scan/ieee-oui.txt', 'r');
		if (db) {
			for (let line; (line = db.read('line')); ) {
				let tab = index(line, '\t');
				if (tab < 6) continue;
				let prefix = substr(line, 0, tab);
				if (prefix in wanted) wanted[prefix] = trim(substr(line, tab+1));
			}
			db.close();
		}
		for (let key in missing)
			vendors[key] = wanted[key] ?? wanted[substr(key, 0, 7)] ?? wanted[substr(key, 0, 6)] ?? null;
	}
	for (let id, row in hosts) {
		let vendor = vendors[substr(uc(replace(id, /:/g, '')), 0, 9)];
		if (!row.name && vendor && length(vendor) <= 192) row.vendor = vendor;
		if (!length(row)) delete hosts[id];
	}
	if (length(vendors) > 1024)
		for (let key in vendors) delete vendors[key];
}

function forward(server, names) {
	try {
		return resolv.query(names, { nameserver: [server], type: ['A', 'AAAA'], timeout: 800, retries: 1 }) ?? {};
	} catch (e) {
		return {};
	}
}

function sample() {
	let bus = ubus.connect(null, 2);
	if (!bus) return;
	function call(object, method, args) {
		try {
			return bus.call(object, method, args ?? {}) ?? {};
		} catch (e) {
			return {};
		}
	}
	let lan = call('network.interface.' + network, 'status');
	let stations = [], neighbours = [];
	if (lan.up && lan.l3_device) {
		// A DHCPv6 interface often has its own logical name on the same VLAN.
		let v6 = call('network.interface.' + network + '6', 'status');
		if (v6.up && v6.l3_device == lan.l3_device) {
			lan['ipv6-address'] = [...(lan['ipv6-address'] ?? []), ...(v6['ipv6-address'] ?? [])];
			lan.route = [...(lan.route ?? []), ...(v6.route ?? [])];
			lan['dns-server'] = [...(lan['dns-server'] ?? []), ...(v6['dns-server'] ?? [])];
		}
		let aps = wireless_interfaces(call('network.wireless', 'status'));
		for (let iface in slice(aps, 0, 64))
			push(stations, call('hostapd.' + iface, 'get_clients').clients ?? {});
		let r = rtnl.const;
		for (let family in [r.AF_INET, r.AF_INET6]) {
			let entries = rtnl.request(r.RTM_GETNEIGH, r.NLM_F_DUMP, { family });
			if (type(entries) == 'array') neighbours = [...neighbours, ...entries];
		}
	}
	let hosts = collect({
		lan, settings, stations, neighbours,
		mdns: enabled(settings.mdns) ? call('umdns', 'hosts', { array: true }) : {}
	}, forward, (server, addrs) => call('network.rrdns', 'lookup', { server, addrs, timeout: 800, limit: 32 }));
	bus.disconnect();
	add_vendors(hosts);
	let at = int(split(fs.readfile('/proc/uptime', 64), ' ')[0]);
	let raw = sprintf('%J', { version: 1, at, ttl: 3 * interval, hosts });
	if (at > 0 && length(raw) <= 524288 && fs.writefile(state + 'hosts.new', raw) == length(raw) &&
	    fs.chmod(state + 'hosts.new', 0600))
		fs.rename(state + 'hosts.new', state + 'hosts.json');
}

uloop.init();
let timer;
timer = uloop.timer(1, () => {
	try {
		sample();
	} catch (e) {
		warn('Client hint sample failed: ', e.message, '\n');
	}
	timer.set(interval * 1000);
});
uloop.run();
