// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as fs from 'fs';
import { cursor } from 'uci';
import { control } from 'wisp.link';

function list(v) {
	return type(v) == 'array' ? v : split(v ?? '', ' ');
}

function check(ok) {
	if (!ok)
		die('wisp setup failed');
}

const protocols = { wisp_link: 'none', wwan: 'dhcp', wwan6: 'dhcpv6' };
const uplinks = keys(protocols);

function interface_add(c, name, metric) {
	let proto = protocols[name];
	check(c.set('network', name, 'interface'));
	let options = name == 'wisp_link' ? { proto, auto: '1' } : { device: '@wisp_link', proto, metric: '' + metric };
	if (proto == 'dhcpv6')
		options = { ...options, reqaddress: 'try', reqprefix: 'no', sourcefilter: '0' };
	for (let k, v in options)
		check(c.set('network', name, k, v));
}

// Never alter a managed file, an existing incompatible interface or a
// foreign firewall zone. A standalone gateway only needs provisioning on
// first use. Install the zone restriction before the device can exist.
export function prepare(managed, bus) {
	let c = cursor(), zone, radios = {};
	for (let pkg in ['network', 'wireless', 'firewall'])
		check(c.load('/etc/config/' + pkg));
	let network = c.get_all('network'), firewall = c.get_all('firewall');
	if (!network.wan || network.wan['.type'] != 'interface')
		return { error: 'wired_down' };
	for (let name, row in network) {
		if (name in uplinks) {
			if (row['.type'] != 'interface' || row.proto != protocols[name] || row.ifname || row.type ||
			    (name == 'wisp_link' ? (row.device || row.auto != '1') : row.device != '@wisp_link'))
				return { error: 'conflict' };
		} else if (row.device in ['wisp0', '@wisp_link'] || row.name == 'wisp0' || 'wisp0' in list(row.ports))
			return { error: 'conflict' };
	}
	for (let name, row in firewall) {
		if (row['.type'] != 'zone')
			continue;
		let members = list(row.network);
		if (row.name == 'wan') {
			if (zone || !('wan' in members) || row.input == 'ACCEPT' || row.forward == 'ACCEPT')
				return { error: 'conflict' };
			zone = { name, members };
		} else if (length(filter(uplinks, n => n in members)) || 'wisp0' in list(row.device))
			return { error: 'conflict' };
	}
	if (!zone)
		return { error: 'conflict' };
	for (let name, row in c.get_all('wireless')) {
		if (name == 'wisp_uplink' || row.ifname == 'wisp0' ||
		    (row['.type'] == 'wifi-iface' && (row.mode == 'sta' && row.disabled != '1' ||
		      length(filter(uplinks, n => n in list(row.network))))))
			return { error: 'conflict' };
		if (row['.type'] != 'wifi-device' || row.type != 'mac80211' || row.disabled == '1' ||
		    !(row.band in ['2g', '5g', '6g']))
			continue;
		radios[row.band] = { name, index: row.radio != null ? int(row.radio) : null };
	}
	if (!length(radios))
		return { error: 'radio_unavailable' };
	let newnets = filter(uplinks, n => !network[n]);
	let members = filter(uplinks, n => !(n in zone.members));
	// A stock WAN has effective metric 0. An Ethernet route to a broken
	// gateway would win even after DHCP succeeded on the STA. Keep any
	// positive WAN metric and choose a lower one on the wireless child.
	let set_metric = !(+network.wan.metric > 0);
	let wan_metric = set_metric ? 100 : +network.wan.metric;
	if (network.wwan && +network.wwan.metric >= wan_metric)
		return { error: 'conflict' };
	if (length(newnets) || length(members) || set_metric) {
		if (managed || fs.stat('/etc/wrtix/managed.json'))
			return { error: 'conflict' };
		// Do not commit unrelated changes pending in another LuCI view.
		for (let pkg in ['firewall', 'network'])
			if (fs.stat('/tmp/.uci/' + pkg)?.size > 0 || fs.stat('/var/run/uci/' + pkg))
				return { error: 'busy' };
		if (set_metric)
			check(c.set('network', 'wan', 'metric', '100'));
		for (let n in newnets)
			interface_add(c, n, min(50, wan_metric - 1));
		if (length(members)) {
			check(c.set('firewall', zone.name, 'network', [...zone.members, ...members]));
			check(c.commit('firewall'));
			check(system('/etc/init.d/firewall reload >/dev/null 2>&1') == 0);
		}
		if (length(newnets) || set_metric) {
			check(c.commit('network'));
			check(control(bus, 'network', 'reload'));
		}
	}
	return { radios };
}

// Mode changes (including pause) must also allow a previously active
// tunnel to be rebound to Ethernet. Do not provision anything on pause.
export function vpn_interface() {
	let c = cursor();
	let vpn = c.load('/etc/config/wisp') ? c.get('wisp', 'main', 'vpn_interface') : null;
	if (type(vpn) != 'string' || !match(vpn, /^[a-zA-Z0-9_]+$/) ||
	    !c.load('/etc/config/network') || c.get('network', vpn, 'proto') != 'openvpn')
		return null;
	return vpn;
}
