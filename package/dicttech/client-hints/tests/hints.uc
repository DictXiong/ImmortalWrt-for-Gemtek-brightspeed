// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import { collect, enabled, interfaces, load_settings, mac } from 'client-hints.hints';

let tests = 0;
function check(condition, message) {
	if (!condition) die(message);
	tests++;
}

const lan = {
	l3_device: 'br-lan.1', 'dns-server': ['192.0.2.1'],
	'ipv4-address': [{ address: '192.0.2.2', mask: 24 }],
	'ipv6-address': [{ address: 'fd00:1::2', mask: 64 }]
};
const mld = '02:aa:00:00:00:01', link = '02:aa:00:00:00:02', other = '02:aa:00:00:00:03';
const zone = 'clients.home.arpa', q = 'm-02aa00000001.' + zone, q2 = 'm-02aa00000002.' + zone;
const ip = '192.0.2.4', ip6 = 'fd00:1::4';
const config = { server: '192.0.2.1', mac_dns_domain: zone };
const sta = { assoc: true, authorized: true };
const n = { dev: lan.l3_device, state: 2, dst: ip, lladdr: link };
const bridge = { '.type': 'network', subnet: ['198.51.100.0/24', 'fd00:2::/64'] };
const networks = load_settings({ main: config, guest: bridge }).networks;
const clients = { [uc(mld)]: { ...sta, mld_addr: mld, links: [{ address: link }] } };
const base = {
	lan,
	stations: [{ network: 'lan', clients }],
	neighbours: [],
	mdns: { 'Tablet.local': { ipv4: [ip] } }
};

function unexpected() { die('unexpected DNS request'); }
const alias = () => ({ [q2]: { A: [ip], AAAA: [ip6] } });
const reply = () => ({ [ip]: 'laptop.' + zone + '.', [ip6]: 'laptop.' + zone });
function sample(opts, lookup, reverse) {
	let options = load_settings({ main: opts.settings ?? config, guest: opts.guest ?? bridge });
	return collect({ ...base, ...opts, settings: options }, lookup ?? alias, reverse ?? reply);
}

check(mac(uc(mld)) == mld, 'normalize case');
check(enabled(null) && enabled('yes') && enabled('on') && !enabled('false') && !enabled('0'), 'UCI switches');
for (let invalid in ['ff:ff:ff:ff:ff:ff', '00:00:00:00:00:00', '01:00:5e:00:00:01', 'bad', null])
	check(!mac(invalid), 'invalid MAC');
let ifaces = interfaces(networks, {
	home: { '.type': 'wifi-iface', mode: 'ap', network: ['lan'], ifname: 'shared' },
	guest: { '.type': 'wifi-iface', mode: 'ap', network: 'guest', ifname: 'shared' },
	other: { '.type': 'wifi-iface', mode: 'ap', network: 'other' },
	mix: { '.type': 'wifi-iface', mode: 'ap', network: 'lan guest' },
	off: { '.type': 'wifi-iface', mode: 'ap', network: 'lan', disabled: 'yes' },
	sta: { '.type': 'wifi-iface', mode: 'sta', network: 'lan' }
}, { r0: { interfaces: [
	{ ifname: 'shared' },
	{ section: 'home', ifname: 'mld0_link0' }, { section: 'home', ifname: 'mld0_link1' },
	{ section: 'guest', ifname: 'mld1' }, { section: 'mix', ifname: 'both' },
	{ section: 'off', ifname: 'disabled' }, { section: 'other', ifname: 'unmanaged' },
	{ section: 'sta', ifname: 'uplink' }, { section: 'home', ifname: 'mixed_link0' },
	{ section: 'guest', ifname: 'mixed_link1' }
] } });
check(length(ifaces) == 2 && ifaces.mld0 == 'lan' && ifaces.mld1 == 'guest', 'only unambiguous managed APs');

let result = sample({}, (server, questions) => {
	check(server == config.server && length(questions) == 2 &&
		index(questions, q) >= 0 && index(questions, q2) >= 0, 'bounded MLD/link alias query');
	return alias();
}, (server, addresses) => {
	check(server == config.server && length(addresses) == 2, 'batch PTR');
	return reply();
});
let row = result[mld];
check(row.name == 'laptop' && row.name_source == 'dns', 'MAC alias and PTR resolve the hostname');
check(row.ipv4 == ip && row.ipv6 == ip6, 'no ARP required');
check(length(row.links) == 1 && row.links[0] == uc(link), 'canonical link for live DHCP lookup');
check(!result[link] && length(result) == 1, 'one client per MLD');
check(!sample({ stations: [] }, unexpected, unexpected)[mld], 'disconnection clears addresses');
check(!sample({ stations: [{ network: 'lan', clients: { [mld]: { ...sta, authorized: false } } }] }, unexpected, unexpected)[mld], 'unauthorized');

// A client can move to a bridged guest SSID before the old neighbour or
// lease expires. Only the current network may supply its name and addresses.
const guest = {
	stations: [{ network: 'guest', clients }],
	neighbours: [{ ...n, state: 4 }, { ...n, lladdr: mld }],
	mdns: { 'wrong.local': { ipv4: ['198.51.100.4'] } }
};
const gq = 'm-02aa00000002.guest.' + zone;
const guestAlias = () => ({ [gq]: { A: ['198.51.100.4'], AAAA: ['fd00:2::4'] } });
let moved = sample(guest, (server, questions) => {
	check(server == config.server && length(questions) == 2 && index(questions, gq) >= 0 &&
		index(questions, 'm-02aa00000001.guest.' + zone) >= 0, 'guest alias via LAN only');
	return guestAlias();
}, (server, addrs) => {
	check(server == config.server && length(addrs) == 2 && index(addrs, ip) < 0, 'ignore stale LAN neighbour');
	return { '198.51.100.4': 'visitor.guest.' + zone + '.' };
})[mld];
check(moved.name == 'visitor' && moved.name_source == 'dns' &&
	moved.ipv4 == '198.51.100.4' && moved.ipv6 == 'fd00:2::4', 'guest DNS without a local guest IP');
check(!sample(guest, guestAlias, () => ({ '198.51.100.4': 'stale.' + zone }))[mld].name,
	'no guest fallback to LAN PTR or mDNS');
check(!sample(guest, () => ({ [gq]: { A: [ip, '203.0.113.4'] } }), unexpected)[mld].ipv4,
	'guest alias must be in the guest subnet');
check(!sample({ ...guest, guest: { ...bridge, subnet: '192.0.0.0/8' } },
	() => ({ [gq]: { A: [ip] } }), unexpected)[mld].ipv4, 'guest prefix cannot override the management network');
check(!sample({ ...guest, neighbours: [], guest: {} }, unexpected, unexpected)[mld],
	'guest requires an explicit network');
check(!sample({ ...guest, neighbours: [], settings: { mac_dns_domain: zone } }, unexpected, unexpected)[mld],
	'guest requires an explicit LAN resolver');
check(!sample({ stations: [...base.stations, ...guest.stations] }, unexpected, unexpected)[mld],
	'conflicting station networks');
// Settings survive between polls, but a previous on-link resolver must not.
let saved = load_settings({ main: config, guest: bridge });
let poll = status => ({ ...base, ...guest, settings: saved, lan: status });
check(collect(poll(lan), guestAlias, () => ({}))[mld].ipv4 == '198.51.100.4', 'active management prefix');
let disconnected = collect(poll({}), unexpected, unexpected)[mld];
check(!disconnected?.ipv4 && !disconnected?.name, 'resolver lost its management route');
check(collect(poll(lan), guestAlias, () => ({}))[mld].ipv6 == 'fd00:2::4', 'reconnected without a reload');
for (let ranges in [[], ['bad', '0.0.0.0/0', '::/0']])
	check(!sample({ ...guest, neighbours: [], guest: { ...bridge, subnet: ranges } }, unexpected, unexpected)[mld],
		'guest requires valid non-default prefixes');

// A single DNS batch can contain clients from both networks.
let mixed = sample({
	stations: [...guest.stations, { network: 'lan', clients: { [other]: sta } }]
}, (server, questions) => {
	let home = 'm-02aa00000003.' + zone;
	check(length(questions) == 3 && index(questions, home) >= 0 && index(questions, gq) >= 0,
		'query the right zone for each station');
	return { ...guestAlias(), [home]: { A: [ip] } };
}, () => ({ [ip]: 'laptop.' + zone, '198.51.100.4': 'visitor.guest.' + zone }));
check(mixed[other].name == 'laptop' && mixed[mld].name == 'visitor', 'mixed LAN and guest reply');

const dhcp6 = { ...lan, 'ipv6-address': [{ address: 'fd00:1::2', mask: 128 }] };
const direct = { target: 'fd00:1::', mask: 64, nexthop: '::' };
const v6lookup = () => ({ [q]: { AAAA: [ip6] } });
check(sample({ lan: { ...dhcp6, route: [direct] } }, v6lookup)[mld].ipv6 == ip6, 'IA_NA with on-link RA prefix');
for (let route in [[], [{ ...direct, nexthop: 'fe80::1' }], [{ ...direct, mask: 0, target: '::' }],
                   [{ ...direct, valid: 0 }], [{ ...direct, type: 6 }]])
	check(!sample({ lan: { ...dhcp6, route } }, v6lookup, unexpected)[mld].ipv6, 'no guessed or routed prefix');
check(!sample({ lan: { ...dhcp6, route: [{ ...direct, target: 'fd00:2::' }] } },
	() => ({ [q]: { AAAA: ['fd00:2::4'] } }), unexpected)[mld].ipv6, 'unrelated on-link prefix');

for (let settings in [{}, { mac_dns_domain: zone }, { server: '192.0.2.1', mac_dns_domain: 'bad..zone' },
                      { ...config, server: '203.0.113.1' }, { ...config, server: '999.0.2.1' }, { ...config, dns: '0' }])
	check(!sample({ settings }, unexpected, unexpected)[mld].ipv4, 'no unsafe alias fallback');
check(!sample({}, () => ({ [q]: { A: ['198.51.100.3', 'bad'], AAAA: ['fd00:2::4'] } }), unexpected)[mld].name,
	'off-link answers');
check(!sample({}, () => ({ [q]: { A: [ip] }, [q2]: { A: ['192.0.2.5'] } }), unexpected)[mld].ipv4,
	'conflicting link aliases');
check(!sample({ neighbours: [{ ...n, lladdr: other }] }, () => ({ [q]: { A: [ip] } }), unexpected)[mld].name,
	'address reassigned');
check(!sample({ neighbours: [{ ...n, dev: 'br-guest' }, { ...n, state: 32 }], settings: {} }, unexpected, unexpected)[mld].ipv4,
	'other VLAN and failed neighbours ignored');

let fallback = { neighbours: [n], settings: {} };
check(sample(fallback, unexpected, () => ({}))[mld].name == 'Tablet', 'mDNS fallback');
check(sample({}, alias, () => ({ [ip]: q }))[mld].name_source == 'mdns', 'synthetic alias never displayed');
let local = sample({ ...fallback, settings: { mdns: 'off', dns: 'false' } }, unexpected, unexpected)[mld];
check(!local.name && local.links[0] == uc(link), 'retain link identity with both resolvers disabled');
let remote = sample({}, alias, () => ({ [ip]: 'reserved-pc.' + zone + '.', [ip6]: q2 }))[mld];
check(remote.name == 'reserved-pc' && remote.name_source == 'dns', 'reserved PTR with only a link MAC and no ARP');
for (let invalid in ['*.', '-.', "unsafe\nname", q2 + '.'])
	check(sample({}, alias, () => ({ [ip]: invalid }))[mld].name == 'Tablet', 'reject invalid PTR');
check(sample({}, alias, () => ({ [ip]: 'host', [ip6]: 'different' }))[mld].name == 'Tablet', 'ambiguous PTR');
let shared = sample({ stations: [...base.stations, { network: 'lan', clients: { [other]: { ...sta, links: [{ address: link }] } } }] },
	(server, questions) => {
		check(index(questions, q2) < 0, 'no alias lookup for a shared link');
		return {};
	}, unexpected);
check(!shared[mld].links && !shared[other].links, 'no DHCP lookup for a shared link');
let many = {};
for (let i = 0; i < 800; i++) many[sprintf('02:11:22:33:%02x:%02x', i >> 8, i & 255)] = sta;
let bounded = sample({ stations: [{ network: 'lan', clients: many }] }, (server, names) => {
	check(length(names) == 512, 'query limit');
	return {};
}, unexpected);
check(length(bounded) == 512, 'cache limit');
printf('client-hints: %d checks passed\n', tests);
