// SPDX-License-Identifier: GPL-2.0-only
// Synthetic radio, clock, DHCP, and nl80211 inputs. No live interfaces.
'use strict';

import * as p from 'wisp.policy';
import { decode } from 'wisp.scan';

let count = 0;
function check(ok, description) {
	if (!ok)
		die('FAIL ' + description);
	count++;
}

const home = {
	id: 'managed_one', ssid: 'One', priority: 100, bands: ['5g', '2g'], auto_connect: true,
	encryption: 'sae', key: 'example credential', mlo: false
};
const other = {
	...home, id: 'local_2', ssid: 'Two', priority: 50,
	encryption: 'psk2', bands: ['2g']
};
const wired = { enabled: true, mode: 'wired', networks: [home, other] };
const auto = { ...wired, mode: 'auto' };
const manual = { ...wired, selected: other.id };
const radios = {
	'2g': { name: 'alpha', index: 0 }, '5g': { name: 'beta', index: 1 }, '6g': { name: 'gamma', index: 2 }
};
const a = { ssid: 'One', band: '5g', bssid: '02:11:22:a0:b0:c0', encryption: 'sae', signal: -62 };
const b = { ...a, band: '2g', signal: -47 };
const c = { ...b, ssid: 'Two', encryption: 'psk2', signal: -23 };
let cells = [a,b,c];

check(!p.wanted(wired) && p.wanted(manual) && p.wanted(auto), 'wired preference and manual selection');
check(!p.force_wifi(auto) && p.force_wifi(manual) && p.force_wifi({ ...auto, mode: 'wireless' }), 'forced wifi');
check(!p.wanted({ ...manual, paused: true }) && !p.wanted({ ...manual, enabled: false }), 'pause and administrative switch');
check(!length(p.eligible(wired)) && length(p.eligible(auto)) == 2 && p.eligible(manual)[0].id == other.id, 'eligible');
check(p.choose(auto, radios, cells, {}).id == 'managed_one/5g', 'priority then configured band');
check(p.choose(auto, radios, cells, { 'managed_one/5g': 99 }).id == 'managed_one/2g', 'back off one band');
check(p.choose(auto, radios, cells, { 'managed_one/5g': 1, 'managed_one/2g': 1 }).id == 'local_2/2g', 'next network');
check(!p.choose(auto, radios, [], {}) && p.choose(manual, radios, [], {}).n.id == other.id, 'manual hidden selection');
check(!p.choose(auto, {}, cells, {}), 'no available radio');
check(!p.choose(auto, radios, [{ ...a, encryption: 'psk2' }], {}), 'reject downgrade to WPA2');
check(!p.choose(auto, radios, [{ ...a, encryption: 'none' }], {}), 'reject downgrade to open');
check(p.choose(auto, radios, [{ ...a, encryption: 'sae-mixed' }], {}).n.encryption == 'sae', 'keep SAE on transition network');
check(!p.choose({ ...auto, networks: [{ ...home, bssid: '02:00:00:00:00:01' }] }, radios, cells, {}), 'BSSID mismatch');
check(p.choose({ ...auto, networks: [{ ...home, bssid: uc(a.bssid) }] }, radios, cells, {}), 'BSSID normalized');
// The address shown after a scan is only a suggestion unless the user pins it.
const nearby = { ...a, bssid: '02:11:22:a0:b0:c1', signal: -38 };
const unlocked = { ...auto, networks: [{ ...home, bssid: '' }] };
const pinned = { ...auto, networks: [{ ...home, bssid: a.bssid }] };
const free = p.choose(unlocked, radios, [a, nearby], {});
const fixed = p.choose(pinned, radios, [a, nearby], {});
check(free.signal == nearby.signal && fixed.signal == a.signal, 'same SSID with a stronger neighbor');
check(p.choose(unlocked, radios, [nearby], {}) && !p.choose(pinned, radios, [nearby], {}), 'pinned AP unavailable');
check(!exists(p.vif(free, radios, 'token')['wifi-iface'].beta.wisp_uplink.config, 'bssid'), 'no implicit STA lock');
check(p.vif(fixed, radios, 'token')['wifi-iface'].beta.wisp_uplink.config.bssid === a.bssid, 'explicit STA lock');
check(!p.choose({ ...auto, networks: [{ ...home, disabled: true }, { ...other, auto_connect: false }] }, radios, cells, {}), 'no unwanted autoconnect');
check(p.choose({ ...auto, networks: [{ ...home, hidden: true }] }, radios, [], {}).n.id == home.id, 'hidden probe');
check(p.fingerprint(home) == p.fingerprint({ ...home, priority: 9 }), 'priority change does not disrupt an uplink');
check(p.fingerprint(home) != p.fingerprint({ ...home, key: 'rotated-secret' }), 'key rotation triggers reconnect');

let campus = { ...home, encryption: 'wpa3', key: '', eap: { password: 'short' } };
let eduroam = { ...auto, networks: [campus] };
for (let encryption in ['none', 'psk2', 'sae', 'sae-mixed', 'wpa2', 'unsupported'])
	check(!p.choose(eduroam, radios, [{ ...a, encryption }], {}), 'no enterprise downgrade');
check(p.choose(eduroam, radios, [{ ...a, encryption: 'wpa3-mixed' }], {}).n.encryption == 'wpa3',
	'keep WPA3 Enterprise on transition network');
check(p.fingerprint(campus) != p.fingerprint({ ...campus, eap: { password: 'updated' } }), 'enterprise rotation');
check(p.fingerprint(campus) == p.fingerprint({ ...campus, priority: 12 }), 'enterprise preference only');

let single = p.vif(p.choose(auto, radios, cells, {}), radios, 'token');
let sta = single['wifi-iface'].beta.wisp_uplink;
check(sta.device[0] == 'beta' && sta.config.radios[0] == 1 && !sta.config.mlo, 'single-link radio');
check(sta.config.network[0] == 'wisp_link' && sta.config.ifname == 'wisp0' && sta.config.mode == 'sta', 'routed interface');
check(index(sprintf('%J', single), home.key) == -1, 'no password in procd');
check(sta.config['.wisp_token'] == 'token' && sta.config.beacon_prot, 'secret reference and protected beacon capability');
check(sta.config['.wisp_hidden'] === false, 'no directed probe for a visible SSID');
let hidden = p.vif({ n: { ...home, hidden: true }, band: '5g' }, radios, 'token');
check(hidden['wifi-iface'].beta.wisp_uplink.config['.wisp_hidden'], 'directed probe for hidden SSID');
let ml = { ...home, mlo: true, bands: ['5g', '6g'] };
let cfg = { ...auto, networks: [ml] };
check(!p.choose(cfg, { '5g': radios['5g'] }, cells, {}), 'dual link requires both radios');
let both = p.vif(p.choose(cfg, radios, cells, {}), radios, 'token')['wifi-iface'].beta.wisp_uplink;
check(join(',', both.device) == 'beta,gamma' && join(',', both.config.radios) == '1,2' && both.config.mlo, 'both uplink radios');
check(!p.choose(cfg, radios, cells, { 'managed_one/mlo': 1 }), 'back off both links together');
let open = p.vif({ n: { ...other, encryption: 'none', key: '' }, band: '2g' }, radios, 'ignored');
check(!exists(open['wifi-iface'].alpha.wisp_uplink.config, '.wisp_token'), 'open wifi receives no key');

let lan = { address: '10.0.3.1', mask: 24 };
for (let address, expected in { '10.0.2.100': true, '10.0.3.4': true, '10.0.4.1': false })
	check(p.overlap(lan, { address, mask: 23 }) == expected, 'partial byte overlap ' + address);
check(!p.overlap(lan, { address: 'fd00::1', mask: 64 }), 'different families');

let attempt = { since: 1000 };
check(!p.progress(attempt, 1041, false, 2, false) && p.progress(attempt, 1042, false, 2, false) == 'timeout', 'association timeout');
check(!p.progress(attempt, 1041, true, 2, false) && !p.progress(attempt, 1067, true, 2, false), 'allow for DHCP after association');
check(p.progress(attempt, 1069, true, 2, false) == 'no_address', 'lease timeout');
attempt.connected = true;
check(!p.progress(attempt, 1070, false, 3, false) && !p.progress(attempt, 1073, true, 3, true), 'one transient loss');
check(p.progress(attempt, 1080, true, 5, true) == 'unstable', 'catch drops between polls');
check(!p.progress(attempt, 1141, false, 6, false) && p.progress(attempt, 1156, false, 6, false) == 'unstable', 'stable interval and persistent loss');

let sample = { capability: 1, frequency: 2437, bssid: uc(a.bssid), signal_mbm: -4680, seen_ms_ago: 3,
	information_elements: [{ type: 0, data: a.ssid }] };
function security(akms, freq) {
	let prefix = '\x01\x00\x00\x0f\xac\x04\x01\x00\x00\x0f\xac\x04';
	return decode({ ...sample, capability: 17, frequency: freq ?? 5220,
		information_elements: [...sample.information_elements, { type: 48, data: prefix + akms }] }).encryption;
}
check(decode(sample).channel == 6 && decode(sample).bssid == a.bssid && decode(sample).encryption == 'none', 'open 2.4 GHz');
check(decode({ ...sample, frequency: 2484 }).channel == 14, 'channel 14');
check(decode({ ...sample, capability: 17 }).encryption == 'unsupported', 'privacy without RSN');
check(security('\x01\x00\x00\x0f\xac\x02') == 'psk2', 'PSK');
check(security('\x01\x00\x00\x0f\xac\x08') == 'sae', 'SAE');
check(security('\x01\x00\x00\x0f\xac\x18', 6135) == 'sae', 'SAE extended key');
check(security('\x02\x00\x00\x0f\xac\x02\x00\x0f\xac\x08') == 'sae-mixed', 'transition SSID');
check(security('\x01\x00\x00\x0f\xac\x02', 6135) == 'unsupported', 'no WPA2 on 6 GHz');
check(security('\x01\x00\x00\x0f\xac\x01') == 'wpa2', 'WPA2 Enterprise');
check(security('\x01\x00\x00\x0f\xac\x05\xc0\x00', 6135) == 'wpa3', 'WPA3 Enterprise with PMF');
check(security('\x02\x00\x00\x0f\xac\x01\x00\x0f\xac\x05\x80\x00') == 'wpa3-mixed', 'Enterprise transition');
check(security('\x01\x00\x00\x0f\xac\x01', 6135) == 'unsupported', 'no WPA2 Enterprise on 6 GHz');
check(security('\x01\x00\x00\x0f\xac\x05') == 'unsupported', 'SHA256 without PMF');
check(security('\x01\x00\x00\x0f\xac\x0c\xc0\x00') == 'unsupported', 'Suite B only');
check(security('\x02\x00\x00\x0f\xac\x01\x00\x0f\xac\x02') == 'unsupported', 'personal enterprise mismatch');
for (let malformed in ['', '\x01\x00\x00\x0f\xac', '\xff\xff\x00\x0f\xac\x08', '\x01\x00\xaa\xbb\xcc\x02'])
	check(security(malformed) == 'unsupported', 'unknown or truncated RSN');
for (let bad in [{ seen_ms_ago: 40000 }, { capability: 0 }, { frequency: 8000 },
    { information_elements: [] }, { information_elements: [{ type: 0, data: 'a\x00b' }] }])
	check(!decode({ ...sample, ...bad }), 'drop stale or malformed SSID');
print('PASS WISP policy and wireless scan: ', count, ' assertions\n');
