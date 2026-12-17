// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as net from 'netaddr';

const limit = 512;
const array = v => type(v) == 'array' ? v : [];
const list = v => type(v) == 'string' ? split(v, /[ \t]+/) : array(v);

export function enabled(value) {
	return value == null || index(['1', 'true', 'yes', 'on', 'enabled'], lc('' + value)) >= 0;
};

export function mac(value) {
	if (type(value) != 'string' || length(value) != 17 || value == '00:00:00:00:00:00')
		return null;
	value = lc(value);
	return match(value, /^[0-9a-f][02468ace](:[0-9a-f]{2}){5}$/) ? value : null;
};

function text(value) {
	return type(value) == 'string' && length(value) <= 192 && index(value, '\x00') < 0 &&
		!match(value, /[[:cntrl:]]/) ? trim(value) : null;
}

function domain(value) {
	if (!text(value) || length(value) > 189 || index(value, '.') < 0)
		return null;
	for (let part in split(lc(value), '.'))
		if (!match(part, /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/))
			return null;
	return lc(value);
}

function name(value, zone) {
	let s = text(value);
	if (!s) return null;
	s = replace(s, /\.$/, '');
	if (zone && substr(lc(s), -length(zone)-1) == '.' + zone)
		s = substr(s, 0, length(s)-length(zone)-1);
	return !s || s == '*' || s == '-' || match(s, /^m-[0-9a-f]{12}(\.|$)/i) ? null : s;
}

// Netifd may report multiple link interfaces belonging to a single hostapd
// object. Only use AP sections attached exclusively to the selected LAN.
export function interfaces(network, sections, runtime) {
	let selected = {}, names = {}, blocked = {};
	for (let s in sections) {
		let nets = list(s.network);
		let ok = s.mode == 'ap' && !enabled(s.disabled ?? '0') && length(nets) == 1 && nets[0] == network;
		selected[s['.name']] = ok;
		if (s.ifname)
			names[s.ifname] = ok;
	}
	let result = {};
	for (let _, radio in runtime) {
		for (let row in array(radio?.interfaces)) {
			let iface = replace(row.ifname ?? '', /_link[0-9]{1,2}$/, '');
			if (!match(iface, /^[a-zA-Z0-9_.-]{1,15}$/))
				continue;
			let ok = row.section ? selected[row.section] : names[iface];
			if (ok) result[iface] = true;
			else blocked[iface] = true;
		}
	}
	return filter(keys(result), k => !blocked[k]);
};

function address(raw) {
	if (type(raw) != 'string' || !match(raw, /^[0-9a-fA-F:.]{2,45}$/))
		return null;
	try {
		let addr = index(raw, ':') < 0 ? net.v4(raw) : net.v6(raw);
		return addr.host.tostring();
	} catch (e) {
		return null;
	}
}

function unique(map, key, value) {
	if (key && value)
		map[key] = key in map && map[key] !== value ? null : value;
}

function endpoint(lan, settings) {
	let ranges = [];
	for (let row in [...array(lan['ipv4-address']), ...array(lan['ipv6-address'])]) {
		let ip = address(row?.address), mask = int(row?.mask);
		if (!ip || !(mask > 0 && mask <= (index(ip, ':') < 0 ? 32 : 128))) continue;
		let prefix = net.new(ip, mask);
		if (prefix) push(ranges, prefix);
	}
	// DHCPv6 IA_NA is a /128. Only an on-link route (RA L bit) on
	// this interface can establish the enclosing prefix. Never infer /64.
	for (let route in array(lan.route)) {
		let target = address(route?.target), mask = int(route?.mask);
		if (!target || index(target, ':') < 0 || !(mask > 0 && mask < 128) ||
		    route.nexthop != '::' || (route.type != null && route.type != 1) ||
		    (route.valid != null && route.valid <= 0)) continue;
		let prefix = net.new(target, mask);
		if (!prefix) continue;
		for (let row in array(lan['ipv6-address'])) {
			let ip = address(row?.address);
			if (ip && prefix.contains(ip)) {
				push(ranges, prefix);
				break;
			}
		}
	}
	function on_lan(ip) {
		for (let range in ranges)
			if (range.contains(ip)) return true;
		return false;
	}
	// MAC aliases may only go to an explicitly configured, on-link resolver.
	// Never let resolv.query() fall back to a public or WAN nameserver.
	let server;
	for (let raw in settings.server ? [settings.server] : array(lan['dns-server'])) {
		let ip = address(raw);
		if (ip && on_lan(ip)) {
			server = ip;
			break;
		}
	}
	return { server, on_lan, zone: settings.server && server ? domain(settings.mac_dns_domain) : null };
}

export function collect(data, lookup, reverse) {
	let settings = data.settings;
	let ep = enabled(settings.dns) ? endpoint(data.lan, settings) : {};
	let owners = {}, by_addr = {}, nodes = {};

	function node(key) {
		if (!key || (!(key in nodes) && length(nodes) >= limit))
			return null;
		return nodes[key] ??= { id: key, ips: {} };
	}
	for (let clients in data.stations) {
		for (let key, row in clients) {
			if (!row?.assoc || !row.authorized) continue;
			let primary = mac(row.mld_addr) ?? mac(key);
			if (!node(primary)) continue;
			unique(owners, primary, primary);
			unique(owners, mac(key), primary);
			for (let link in slice(array(row.links), 0, 16))
				unique(owners, mac(link?.address), primary);
		}
	}

	for (let row in data.neighbours) {
		if (!data.lan.l3_device || row.dev != data.lan.l3_device ||
		    !(row.state & 0xde) || (row.state & 0x21)) continue;
		let id = mac(row.lladdr), ip = address(row.dst);
		if (!id || !ip) continue;
		let sta = node(id in owners ? owners[id] : id);
		if (!sta) continue;
		unique(by_addr, ip, sta.id);
		if (length(sta.ips) < 16)
			sta.ips[ip] = 'neighbor';
	}

	let queries = {}, ptr = {}, mdns = {};
	// Keep link identities, never a copy of a DHCP lease. rpcd matches these
	// keys against its live static bindings and unexpired leases on each read.
	for (let id, primary in owners) {
		if (!primary) continue;
		let sta = nodes[primary];
		if (id != primary && length(sta.links) < 16)
			push(sta.links ??= [], uc(id));
		if (ep.zone && length(queries) < limit)
			queries['m-' + replace(id, /:/g, '') + '.' + ep.zone] = sta;
	}

	if (length(queries)) {
		let answers = lookup(ep.server, keys(queries));
		for (let q, sta in queries) {
			let ans = answers[q];
			for (let raw in [...array(ans?.A), ...array(ans?.AAAA)]) {
				let ip = address(raw);
				if (ip && ep.on_lan(ip))
					unique(sta.aliases ??= {}, index(ip, ':') < 0 ? 'v4' : 'v6', ip);
			}
		}
		for (let _, sta in nodes) {
			for (let ip in values(sta.aliases ?? {})) {
				if (!ip) continue;
				unique(by_addr, ip, sta.id);
				sta.ips[ip] = 'dns';
			}
		}
	}
	if (ep.server) {
		let addresses = filter(keys(by_addr), ip => by_addr[ip] && !match(ip, /^fe[89ab]/) &&
			ep.on_lan(ip));
		if (length(addresses))
			ptr = reverse(ep.server, slice(addresses, 0, limit));
	}
	if (enabled(settings.mdns)) {
		for (let host, item in data.mdns) {
			if (!match(host, /\.local\.?$/i)) continue;
			for (let ip in [...array(item?.ipv4), ...array(item?.ipv6)])
				unique(mdns, address(ip), name(host, 'local'));
		}
	}

	let result = {};
	for (let _, sta in nodes) {
		let hint = {}, names = {};
		if (sta.links) hint.links = sta.links;
		for (let ip, source in sta.ips) {
			if (by_addr[ip] != sta.id) continue;
			let field = index(ip, ':') < 0 ? 'ipv4' : 'ipv6';
			if (!hint[field] || source == 'dns' || match(hint[field], /^fe[89ab]/))
				hint[field] = ip;
			unique(names, 'dns', name(ptr[ip], ep.zone));
			unique(names, 'mdns', mdns[ip]);
		}
		if (names.dns || names.mdns) {
			hint.name = names.dns || names.mdns;
			hint.name_source = names.dns ? 'dns' : 'mdns';
		}
		result[sta.id] = hint;
	}
	return result;
};
