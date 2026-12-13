// SPDX-License-Identifier: GPL-2.0-only
// Only run via runtime.py, which relocates every write into a private tree.
'use strict';
import * as fs from 'fs';
import * as link from 'wisp.link';
import { prepare } from 'wisp.setup';

let count = 0;
function test(ok, why) {
	if (!ok)
		die('FAIL ' + why);
	count++;
}

let net = "config interface 'wan'\n option proto 'dhcp'\n option device 'eth9'\n";
let wifi = "config wifi-device 'unit7'\n option type 'mac80211'\n option band '5g'\n option radio '1'\n";
let firewall = "config zone 'internet'\n option name 'wan'\n list network 'wan'\n option input 'REJECT'\n option forward 'REJECT'\n";
let interfaces = {}, calls = [], service;
function get(name) {
	return fs.readfile('./etc/config/' + name);
}
function put(name, value) {
	test(fs.writefile('./etc/config/' + name, value), 'write synthetic UCI ' + name);
}
function init() {
	put('network', net);
	put('wireless', wifi);
	put('firewall', firewall);
}

let bus = {
	call: function(object, method, args) {
		let iface = substr(object, length('network.interface.'));
		if (method == 'status')
			return interfaces[iface] ?? {};
		push(calls, object + '.' + method);
		if (method == 'set_data')
			service = args.data;
		if (method == 'add_dynamic')
			interfaces[args.name] = { ...args, dynamic: true };
		if (method == 'remove')
			delete interfaces[iface];
		if (method == 'down' || method == 'up')
			interfaces[iface].autostart = method == 'up';
		return null;
	}
};

for (let reason, expected in { certificate: 'certificate_failed', authentication: 'auth_failed', other: null }) {
	let source = { call: function(obj, method) {
		test(obj == 'wpa_supplicant.wisp0' && method == 'eapol_status', 'read only WISP EAP status');
		return { last_error: reason };
	} };
	test(link.authentication_error(source) === expected, 'report only known EAP errors');
}
test(link.authentication_error({ call: () => null }) == null, 'supplicant unavailable');

init();
test(prepare(true, bus).error == 'conflict', 'managed provisioning never changes UCI');
fs.writefile('./etc/wrtix/managed.json', '{}');
test(prepare(false, bus).error == 'conflict', 'managed device without WISP profile');
fs.unlink('./etc/wrtix/managed.json');
fs.writefile('./tmp/.uci/firewall', 'pending');
test(prepare(false, bus).error == 'busy', 'unrelated UCI deltas');
fs.unlink('./tmp/.uci/firewall');
test(net == get('network') && firewall == get('firewall') && !length(calls), 'untouched before first use');
let settings = prepare(false, bus);
test(settings.radios?.['5g']?.name == 'unit7' && settings.radios['5g'].index == 1, 'standalone radio discovery');
let first = get('network');
test(index(first, "metric '100'") >= 0 && index(first, "metric '50'") >= 0, 'stock gateway route priority');
for (let name in ['wwan', 'wwan6', 'wisp_link'])
	test(index(first, "'" + name + "'") >= 0 && index(get('firewall'), "'" + name + "'") >= 0, 'WAN zone member ' + name);
test(index(first, "'@wisp_link'") >= 0 && get('wireless') == wifi, 'child protocols and AP unchanged');
test(prepare(true, bus).radios?.['5g']?.name == 'unit7', 'preprovisioned device');
test(get('network') == first && join(',', calls) == 'network.reload' &&
	fs.readfile('./firewall-reloads') == "reload\n", 'idempotent setup');

for (let name, extra in {
	network: "config interface 'wwan'\n option proto 'static'\n",
	wireless: "config wifi-iface 'other'\n option mode 'sta'\n",
	firewall: "config zone 'other'\n option name 'lan'\n list network 'wwan6'\n"
}) {
	init();
	let bad = get(name) + extra;
	put(name, bad);
	test(prepare(false, bus).error == 'conflict' && bad == get(name), 'do not adopt ' + name);
}
init();
put('firewall', replace(firewall, 'REJECT', 'ACCEPT'));
test(prepare(false, bus).error == 'conflict', 'unsafe upstream zone');

interfaces.wan = { proto: 'dhcp', device: 'eth9', autostart: true };
interfaces.wan6 = { proto: 'dhcpv6', device: 'eth9', autostart: true };
calls = [];
test(link.wired(bus, true, true), 'suspend wired defaults');
test(join(',', calls) == 'network.add_dynamic,network.interface.wan.down,network.interface.wan6.down', 'claim before release');
test(link.wired(bus, true, true) && length(calls) == 3, 'no repeated writes');
test(interfaces.wisp_hold.dynamic && interfaces.wisp_hold.device == 'eth9', 'carrier retained');
test(link.wired(bus, false) && !interfaces.wisp_hold && interfaces.wan.autostart && interfaces.wan6.autostart, 'restore both and release');
test(calls[5] == 'network.interface.wisp_hold.remove', 'hold released last');
interfaces.wisp_hold = { dynamic: false, proto: 'none', device: 'eth9' };
test(!link.wired(bus, true) && interfaces.wan.autostart, 'foreign carrier claim');
test(link.wired(bus, false) && interfaces.wisp_hold, 'leave foreign claim alone');
delete interfaces.wisp_hold;
interfaces.wan.autostart = false;
test(link.wired(bus, false, true) && !interfaces.wan6.autostart, 'only suppress RA');
test(link.wired(bus, false) && !interfaces.wan.autostart && interfaces.wan6.autostart, 'respect prior manual down');

interfaces.wwan = { up: true, l3_device: 'wisp0', 'ipv4-address': [{address:'10.0.4.1',mask:24}] };
interfaces.wwan6 = { up: true, l3_device: 'wisp0', 'ipv6-address': [{address:'fd00::1'},{address:'2001:db8::1'}] };
interfaces.lan = { 'ipv4-address': [{address:'10.0.5.1',mask:24}] };
let lease = link.leases(bus, 'wwan');
test(!lease.conflict && lease.ipv6 == '2001:db8::1', 'prefer routable IPv6');
interfaces.guest = { 'ipv4-address': [{address:'10.0.5.1',mask:23}] };
test(link.leases(bus, 'wwan').conflict, 'guest collision');
interfaces.guest = {};
interfaces.lan['ipv6-address'] = [{address: 'fd00::2', mask: 64}];
interfaces.wwan6['ipv6-address'][0].mask = 128;
interfaces.wwan6['ipv6-address'][1].mask = 64;
test(link.leases(bus, 'wwan').conflict, 'IPv6 guest or LAN collision even without a matching IPv4 subnet');
interfaces.lan['ipv6-address'] = [];
interfaces.wwan6.l3_device = 'eth9';
test(link.leases(bus, 'wwan').conflict, 'wrong IPv6 device');
interfaces.wwan6.l3_device = 'wisp0';
interfaces.wwan.l3_device = 'eth9';
test(link.leases(bus, 'wwan').conflict, 'do not route an unrelated device');

let trial = { band: '5g', n: { ssid: 'Fixture', key: 'testing only', encryption: 'sae', mlo: false } };
let secret = './var/run/wisp/credential';
test(link.attach(bus, trial, settings.radios), 'temporary station');
test(fs.stat(secret).mode == 0600 && json(fs.readfile(secret)).key == trial.n.key, 'private credential');
test(index(sprintf('%J', service), trial.n.key) == -1, 'public procd metadata has no credential');
test(link.detach(bus) && !fs.stat(secret) && !length(service), 'clear credential and service data');
trial.n.encryption = 'none';
trial.n.key = '';
test(link.attach(bus, trial, settings.radios) && !fs.stat(secret), 'open association never sees an old credential');
test(link.detach(bus), 'detach open');
print('PASS WISP integration: ', count, ' assertions\n');
