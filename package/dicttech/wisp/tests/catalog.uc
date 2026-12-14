// SPDX-License-Identifier: GPL-2.0-only
// Run with catalog.py. It provides a private, path-relocated subject.uc.
'use strict';

import * as fs from 'fs';
import { load, summary, change, reveal } from './subject.uc';

const managed = './config/wisp';
const local = './config/wisp_local';
const id = 'managed_hotel';
const key1 = 'sample-one';
const key2 = 'sample-two';
const key3 = 'sample-three';
let assertions = 0;

function expect(ok, description) {
	if (!ok)
		die('FAIL ' + description);
	assertions++;
}

function write(path, content) {
	let f = fs.open(path, 'w', 0600);
	expect(f && f.write(content) === length(content), 'write fixture');
	f.close();
}

function preset(ssid, key, security, mac) {
	let text = "config wisp 'main'\n option enabled '1'\n option mode 'wired'\n";
	if (ssid)
		text += "config uplink 'hotel'\n option ssid '" + ssid + "'\n" +
			" option encryption '" + (security ?? 'psk2') + "'\n option key '" + key + "'\n" +
			" option bssid '" + (mac ?? '02:AA:00:00:00:01') + "'\n" +
			" list bands '5g'\n list bands '2g'\n";
	write(managed, text);
	return text;
}

function request(action, name, patch) {
	let before = fs.readfile(managed), r = change(action, name, patch);
	expect(r.ok === true && length(r) == 2, action + ' succeeded');
	expect(before === fs.readfile(managed), action + ' preserved managed policy');
	expect(fs.stat(local).mode == 0600, action + ' committed privately');
	return r.id;
}

function reject(error, action, name, patch) {
	let before = fs.readfile(local), r = change(action, name, patch);
	expect(r.ok === false && length(r) == 2 && r.error === error, action + ' expected ' + error);
	expect(fs.readfile(local) === before, 'invalid request left no changes');
}

function find(name) {
	for (let network in load().networks)
		if (network.id === name)
			return network;
	return null;
}

function check_reveal(n, expected) {
	let before = fs.readfile(local), answer = reveal(n.id, n.ssid, n.encryption, n.bssid);
	expect(length(answer) == 2 && (expected == null ?
		(answer.ok === false && answer.error === 'key_unavailable' && !exists(answer, 'key')) :
		(answer.ok === true && answer.key === expected)), 'personal key disclosure boundary');
	expect(fs.readfile(local) === before, 'viewing a password never writes an override');
}

let state = load();
expect(!state.enabled && !state.managed && !state.mode_overridden && state.mode === 'wired',
	'standalone defaults');
reject('invalid_action', 'bogus', '');
reject('invalid_id', 'remove', '../wisp');
reject('not_found', 'connect', 'managed_missing');
reject('invalid_mode', 'mode', '', { mode: 'unexpected' });
reject('invalid_data', 'save', '', []);
reject('invalid_data', 'save', '', { source: 'managed' });

let open = { ssid: 'Lobby', encryption: 'none' };
let localId = request('save', '', open);
let n = find(localId);
expect(!n.has_key && !n.auto_connect && n.priority === 50 && n.source === 'local', 'open defaults');
check_reveal(n, null);
expect(join(',', n.bands) === '5g,2g', 'default bands');
fs.chmod(local, 0644);
request('connect', localId);
state = load();
expect(state.enabled && state.selected === localId && state.mode === 'auto', 'standalone activation');
request('disconnect');
expect(load().paused && !load().selected, 'pause');
request('resume');
expect(!load().paused && !load().selected, 'resume');
request('mode', '', { mode: 'default' });
expect(!load().enabled && !load().mode_overridden, 'standalone reset');

let secure = { ssid: ' 旅馆\'\\ " #; ', encryption: 'sae', key: ' demo\'\\ " #; ',
	bands: ['6g', '5g'], mlo: true, hidden: true };
let secureId = request('save', '', secure);
n = find(secureId);
expect(n.ssid === secure.ssid && n.key === secure.key && n.auto_connect && n.mlo &&
	n.hidden && join(',', n.bands) === '6g,5g', 'exact quoted UCI round trip');
check_reveal(n, secure.key);
for (let changed in [{ id: '' }, { id: '../wisp' }, { id: localId }, { ssid: 'Other' },
                     { encryption: 'psk2' }, { bssid: '02:00:00:00:00:09' }])
	check_reveal({ ...n, ...changed }, null);
request('save', secureId, { priority: 0 });
expect(find(secureId).key === secure.key && find(secureId).priority === 0, 'local sparse edit');
reject('key_required', 'save', secureId, { ssid: 'Elsewhere' });
reject('key_required', 'save', secureId, { bssid: '02:11:22:33:44:55' });
reject('invalid_id', 'reset', secureId);
request('remove', secureId);
check_reveal(n, null);
expect(!find(secureId), 'forget local');
let next = request('save', '', { ...open, ssid: '01234567890123456789012345678901' });
expect(next !== secureId && next !== localId, 'stable local identifiers');
request('remove', next);

let psk = { ssid: 'Suite', encryption: 'psk2' };
for (let invalid in ['', '012345678901234567890123456789012', '一二三四五六七八九十十',
                     'line\nbreak', 'bad\x00tail', '\t', '\x7f', 1234])
	reject('invalid_ssid', 'save', '', { ...open, ssid: invalid });
for (let invalid in ['short', 'abcdefg\n', 'abcdefg\x00', 'a123456\x7f', true, ['array']])
	reject('invalid_key', 'save', '', { ...psk, key: invalid });
for (let invalid in ['00:00:00:00:00:00', '01:00:11:22:33:44', 'ff:ff:ff:ff:ff:ff',
                     '02:00:11:22:33:44\x00', 'xxx'])
	reject('invalid_bssid', 'save', '', { ...open, bssid: invalid });
for (let invalid in [[], ['6g'], ['5g', '5g'], ['23g'], '5g'])
	reject('invalid_bands', 'save', '', { ...open, bands: invalid });
for (let invalid in [-1, 1001, '50', 0.5, false])
	reject('invalid_priority', 'save', '', { ...open, priority: invalid });
reject('invalid_encryption', 'save', '', { ...open, encryption: 'wep' });
reject('invalid_key', 'save', '', { ...open, key: key1 });
reject('invalid_mlo', 'save', '', { ...secure, bands: ['5g', '2g', '6g'] });
reject('invalid_data', 'save', '', { ...open, hidden: '1' });
reject('key_required', 'save', '', psk);
let hex = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
reject('invalid_key', 'save', '', { ...secure, key: hex });
reject('invalid_key', 'save', '', { ...psk, key: hex + '0' });
reject('invalid_key', 'save', '', { ...psk, key: 'x' + substr(hex, 1) });
let hexId = request('save', '', { ...psk, key: hex, priority: 1000, bands: ['5g'] });
expect(find(hexId).key === hex && join(',', find(hexId).bands) === '5g', 'raw PSK and single band');
check_reveal(find(hexId), hex);
reject('key_required', 'save', hexId, { encryption: 'sae' });
request('remove', hexId);

let original = preset('Lobby', key1);
let draft = "wisp.main.enabled='0'\n";
write('./delta/wisp', draft);
state = load();
expect(state.managed && state.enabled && state.mode === 'wired' && length(state.networks) == 2,
	'ignore pending delta, keep same-SSID networks distinct');
request('mode', '', { mode: 'wired' });
expect(load().mode_overridden, 'explicit mode equal to current default');
request('connect', id);
expect(load().mode === 'wired' && load().selected === id, 'manual selection while wired');
request('mode', '', { mode: 'wireless' });
expect(load().selected === '' && load().mode === 'wireless', 'mode clears selection');
request('mode', '', { mode: 'default' });
expect(!load().mode_overridden && load().mode === 'wired', 'return to policy');
request('save', id, { priority: 75 });
let saved = find(id);
check_reveal(saved, key1);
expect(find(id).overridden && find(id).priority === 75 && index(fs.readfile(local), key1) < 0,
	'managed credentials are not copied');
reject('key_required', 'save', id, { ssid: 'Suite' });
reject('key_required', 'save', id, { encryption: 'sae' });
reject('key_required', 'save', id, { bssid: '' });
preset('Lobby', key2);
check_reveal(saved, key2);
expect(find(id).key === key2 && find(id).priority === 75, 'policy rotation with unrelated local edit');
request('save', id, { key: key3, bssid: '' });
check_reveal(saved, null);
check_reveal(find(id), key3);
preset('Lobby', key1);
expect(find(id).key === key3 && find(id).bssid === '', 'explicit key and clear BSSID survive rotation');
state = load();
state.extra = key1;
state.networks[0].runtime = key1;
let pub = summary(state), encoded = sprintf('%J', pub);
expect(index(encoded, key1) < 0 && index(encoded, key3) < 0 &&
	!exists(pub.networks[0], 'key') && pub.networks[0].has_key, 'whitelist private fields');
request('connect', id);
preset('Lobby', key2);
expect(load().selected === id && find(id).key === key3, 'manual choice survives password changes');
preset('Renamed', key2);
expect(!find(id).overridden && find(id).key === key2 && load().selected === '', 'reused ID with new SSID');
preset('Lobby', key2, 'sae');
expect(!find(id).overridden && find(id).key === key2, 'reused ID with new security');
preset('Lobby', key2, 'psk2', '02:AA:00:00:00:02');
expect(!find(id).overridden && find(id).key === key2, 'reused ID with new BSSID');
preset();
expect(!find(id) && !load().selected && find(localId).source === 'local', 'orphan stays inactive');
preset('Lobby', key2);
request('reset', id);
expect(!find(id).overridden && find(id).key === key2 && index(fs.readfile(local), key3) < 0,
	'restore managed entry');
request('save', id, { encryption: 'none' });
expect(!find(id).has_key && !find(id).auto_connect, 'open downgrade drops credentials and auto-connect');
request('remove', id);
expect(find(id).disabled, 'managed tombstone');
check_reveal(find(id), null);
reject('disabled', 'connect', id);
reject('disabled', 'save', id, { priority: 100 });
request('reset', id);
expect(!find(id).disabled && !find(id).overridden, 'clear tombstone');
request('remove', id);
preset('New lobby', key1);
expect(!find(id).disabled && !find(id).overridden, 'stale tombstone does not follow identifier');
expect(fs.readfile('./delta/wisp') === draft && !fs.access('./delta/wisp_local'), 'no transaction residue');

// An edit to the radio settings must remain internally valid after a
// managed policy change, while still allowing unrelated changes through.
let dual = preset('Station', key1, 'sae');
write(managed, replace(dual, "list bands '2g'", "list bands '6g'"));
request('save', id, { mlo: true });
preset('Station', key2, 'sae');
expect(find(id).mlo && join(',', find(id).bands) === '5g,6g' && find(id).key === key2,
	'local MLO survives new baseline with incompatible bands');
request('reset', id);
expect(!find(id).mlo && join(',', find(id).bands) === '5g,2g', 'reset restores latest bands');
request('save', id, { encryption: 'psk2', key: key3 });
write(managed, replace(dual, "list bands '2g'", "list bands '6g'"));
expect(find(id).encryption === 'psk2' && join(',', find(id).bands) === '5g,2g',
	'local security change retains compatible bands');
request('reset', id);

// Enterprise credentials form a single private unit, including their trust settings.
let auth = {
	eap_type: 'peap', auth: 'MSCHAPV2', identity: 'sample account', anonymous_identity: 'example outer',
	ca_cert: 'system', domain_match: 'radius.example.invalid', password: 'x'
};
let school = { ssid: 'Campus', encryption: 'wpa2', eap: auth };
let login = { eap_type: 'peap', auth: 'MSCHAPV2', identity: 'test-login', password: 'demo' };
let unverified = { ...login, verify_server: false };
reject('invalid_domain', 'save', '', { ...school, eap: login });
reject('invalid_domain', 'save', '', { ...school, eap: { ...login, verify_server: true } });
reject('invalid_ca', 'save', '', { ...school, eap: { ...login, domain_match: auth.domain_match } });
for (let value in [null, 0, 1, '', 'false', '0', '1', [], {}])
	reject('invalid_trust', 'save', '', { ...school, eap: { ...login, verify_server: value } });
for (let conflict in [{ domain_match: auth.domain_match }, { ca_cert: 'system' }, { ca_cert: null }])
	reject('invalid_trust', 'save', '', { ...school, eap: { ...unverified, ...conflict } });
reject('invalid_identity', 'save', '', { ...school, eap: { ...unverified, identity: '' } });
reject('invalid_password', 'save', '', { ...school, eap: { ...unverified, password: '' } });
reject('invalid_client', 'save', '', { ...school, eap: { eap_type: 'tls', identity: 'test', verify_server: false } });
reject('eap_required', 'save', '', { ssid: 'Campus', encryption: 'wpa2' });
reject('invalid_key', 'save', '', { ...school, key: key1 });
reject('invalid_eap', 'save', '', { ...open, eap: auth });
reject('invalid_eap', 'save', '', { ...secure, eap: auth });
reject('invalid_bands', 'save', '', { ...school, bands: ['6g'] });
for (let domain in ['', '123.12.3.4', 'host', 'example..invalid', '.example', 'example.', '-a.example',
    '*.example.invalid', 'example.invalid;other.example', 'bad.example\n', 'test".example'])
	reject('invalid_domain', 'save', '', { ...school, eap: { ...auth, domain_match: domain } });
for (let change in [{ eap_type: 'fast' }, { auth: 'PAP' }, { auth: 'EAP-MSCHAPV2' }, { auth: true },
    { ca_cert_usesystem: false }, { private_key: 'x' }, { private_key_passwd: 'x' }, { eap_type: 'tls' }])
	reject('invalid_eap', 'save', '', { ...school, eap: { ...auth, ...change } });
for (let value in ['', null, 1, 'bad\x00field', 'test\nfield', sprintf('%0254d', 1)]) {
	reject('invalid_identity', 'save', '', { ...school, eap: { ...auth, identity: value } });
	reject('invalid_identity', 'save', '', { ...school, eap: { ...auth, anonymous_identity: value } });
	reject('invalid_password', 'save', '', { ...school, eap: { ...auth, password: value } });
}
for (let ca in ['', 'none', '/tmp/file', 'blob://wisp-cert', b64enc(sprintf('%0100d', 1))])
	reject('invalid_ca', 'save', '', { ...school, eap: { ...auth, ca_cert: ca } });
let tls = { eap_type: 'tls', identity: auth.identity, domain_match: auth.domain_match, ca_cert: auth.ca_cert };
reject('invalid_client', 'save', '', { ...school, eap: tls });
let ca = b64enc('-----BEGIN CERTIFICATE-----\n' + sprintf('%0120d', 1) + '\n-----END CERTIFICATE-----\n');
let pem = b64enc('-----BEGIN PRIVATE KEY-----\n' + sprintf('%0120d', 2) + '\n-----END PRIVATE KEY-----\n');
tls = { ...tls, ca_cert: ca, client_cert: ca, private_key: pem, private_key_passwd: 'sample passphrase' };
reject('invalid_client', 'save', '', { ...school, eap: { ...tls, private_key: ca } });
reject('invalid_client', 'save', '', { ...school, eap: { ...tls, client_cert: pem } });
reject('invalid_eap', 'save', '', { ...school, eap: { ...tls, password: key1 } });
let campus = request('save', '', school);
check_reveal(find(campus), null);
request('save', campus, { priority: 92 });
expect(find(campus).eap.password == 'x' && find(campus).priority == 92, 'sparse enterprise edit');
for (let change in [{ ssid: 'Other' }, { encryption: 'wpa3' }, { bssid: '02:11:22:33:44:55' }])
	reject('eap_required', 'save', campus, change);
reject('invalid_eap', 'save', campus, { eap: { domain_match: 'other.example' } });
let current = () => filter(summary(load()).networks, n => n.id == campus)[0].eap;
expect(current().verify_server === true && current().domain_match == auth.domain_match, 'legacy verifies');
reject('invalid_eap', 'save', campus, { eap: { verify_server: false } });
request('save', campus, { eap: unverified });
request('save', campus, { priority: 75 });
expect(find(campus).eap.verify_server === false && find(campus).eap.password == login.password,
	'opt-out survives local UCI round trip');
expect(current().verify_server === false && !exists(current(), 'domain_match') && !exists(current(), 'custom_ca'),
	'status distinguishes an unverified server from system CAs');
expect(index(sprintf('%J', summary(load())), login.identity) < 0, 'unverified identity hidden');
reject('eap_required', 'save', campus, { ssid: 'Other' });
request('save', campus, { eap: { ...auth, verify_server: true } });
expect(current().verify_server === true && find(campus).eap.password == auth.password, 'verification restored');
request('save', campus, { encryption: 'wpa3', eap: tls, bands: ['5g', '6g'], mlo: true });
check_reveal(find(campus), null);
expect(!exists(find(campus).eap, 'password') && find(campus).eap.private_key === pem, 'TLS replaces password');
encoded = sprintf('%J', summary(load()));
for (let private in [tls.identity, tls.private_key_passwd, pem, ca, 'client_cert', 'private_key', '"identity"'])
	expect(index(encoded, private) < 0, 'redacted enterprise status');
request('save', campus, { encryption: 'sae', key: key3 });
expect(!exists(find(campus), 'eap') && index(fs.readfile(local), pem) < 0, 'personal removes private key');
request('remove', campus);
let base = preset() + "config uplink hotel\n option ssid 'School'\n option encryption 'wpa2'\n";
for (let k, v in auth)
	base += " option " + k + " '" + v + "'\n";
write(managed, base);
request('save', id, { priority: 91 });
expect(index(fs.readfile(local), auth.identity) < 0 && index(fs.readfile(local), 'password') < 0,
	'no managed credential copied');
write(managed, replace(base, "password 'x'", "password 'rotated'"));
expect(find(id).eap.password == 'rotated' && find(id).priority == 91, 'inherit password rotation');
request('save', id, { eap: tls });
request('save', id, { priority: 92 });
expect(find(id).eap.private_key == pem && !exists(find(id).eap, 'password'), 'complete local TLS override');
request('connect', id);
write(managed, replace(base, auth.domain_match, 'new.example.invalid'));
expect(!find(id).overridden && find(id).eap.eap_type == 'peap' && !load().selected, 'server change expires override');
write(managed, base);
request('reset', id);
expect(index(fs.readfile(local), pem) < 0 && find(id).eap.password == 'x', 'reset clears private material');
let minimal = replace(replace(base, " option ca_cert 'system'\n", ''), " option domain_match '" + auth.domain_match + "'\n", '');
write(managed, minimal);
expect(load().error == 'config_error', 'missing trust settings do not opt out');
for (let value in ['false', 'off', '00', '2', '1']) {
	write(managed, minimal + " option verify_server '" + value + "'\n");
	expect(load().error == 'config_error', 'invalid UCI opt-out or incomplete verified profile');
}
write(managed, base);
request('save', id, { priority: 87 });
request('connect', id);
write(managed, minimal + " option verify_server '0'\n");
expect(!find(id).overridden && !load().selected && find(id).eap.verify_server === false,
	'removing server trust invalidates selections and overrides');
request('save', id, { priority: 88 });
expect(index(fs.readfile(local), 'verify_server') < 0 && index(fs.readfile(local), auth.identity) < 0,
	'sparse edit does not copy the managed opt-out or account');
request('connect', id);
write(managed, base);
expect(!find(id).overridden && !load().selected && find(id).eap.ca_cert == 'system',
	'restoring server trust invalidates selections and overrides');
request('save', id, { eap: unverified });
expect(find(id).eap.verify_server === false && !exists(find(id).eap, 'ca_cert'), 'local replacement can opt out');
request('reset', id);
expect(find(id).eap.ca_cert == 'system' && index(fs.readfile(local), login.identity) < 0, 'reset restores trust');
fs.chmod(managed, 0644);
expect(load().error == 'config_error', 'managed enterprise permissions');
fs.chmod(managed, 0600);

write(managed, "config wisp main\n option enabled '0'\n");
reject('disabled', 'connect', localId);
reject('disabled', 'mode', '', { mode: 'auto' });
request('mode', '', { mode: 'default' });
expect(!load().enabled && load().managed, 'policy disable wins');
write(managed, original);
fs.chmod(managed, 0644);
expect(load().error === 'config_error', 'unsafe key permissions');
check_reveal(saved, null);
fs.chmod(managed, 0600);
write(managed, "config wisp main\n option enabled '1'\n bad-command " + key1 + "\n");
expect(!load().enabled && !length(load().networks), 'malformed UCI fails closed');
reject('config_error', 'mode', '', { mode: 'wireless' });
write(managed, '');
let localDraft = "wisp_local.main.mode='wireless'\n";
write('./delta/wisp_local', localDraft);
request('mode', '', { mode: 'wired' });
expect(load().mode === 'wired' && fs.readfile('./delta/wisp_local') === localDraft,
	'local commits also bypass pending UCI changes');
let full = '';
for (let i = 1; i <= 64; i++)
	full += "config uplink 'local_" + i + "'\n option encryption 'none'\n option ssid 'Fixture'\n";
write(local, full);
reject('limit_reached', 'save', '', open);
printf("PASS %d WISP catalog assertions\n", assertions);
