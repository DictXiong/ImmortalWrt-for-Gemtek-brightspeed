// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as fs from 'fs';
import { cursor } from 'uci';
import { sha256 } from 'digest';
const eap = require('wisp.eap');

const CONFIG = '/etc/config';
const LOCAL = 'wisp_local';
const LIMIT = 64;
const MODES = ['auto', 'wired', 'wireless'];
const FLAGS = ['hidden', 'mlo', 'auto_connect'];
const FIELDS = ['ssid', 'encryption', 'bssid', 'priority', 'bands', ...FLAGS];

function check(ok) {
	if (!ok)
		die('wisp configuration error');
}

// Loading an absolute path bypasses both the alternate config directory and
// uncommitted UCI deltas. Never expose a partially staged policy or save a
// password in the shared delta directory.
function read(c, name) {
	let path = CONFIG + '/' + name, st = fs.lstat(path);
	if (!st)
		return {};
	check(st.type == 'file' && c.load(path));
	let sections = c.get_all(name);
	check(sections);
	for (let id, s in sections)
		check((!exists(s, 'key') && !eap.from_options(s)) || st.mode == 0600);
	return sections;
}

function flag(v) {
	check(v === '0' || v === '1');
	return v === '1';
}

function options(s) {
	let out = {};
	for (let k in [...FIELDS, 'key']) {
		if (!exists(s, k))
			continue;
		let v = s[k];
		if (index(FLAGS, k) >= 0)
			v = flag(v);
		else if (k == 'priority') {
			check(type(v) == 'string' && match(v, /^[0-9]{1,4}$/));
			v = int(v);
		}
		else if (k == 'bands' && type(v) == 'string')
			v = [v];
		out[k] = v;
	}
	let auth = eap.from_options(s);
	if (auth)
		out.eap = auth;
	// UCI interprets setting an empty option as deleting it.
	if (s['.type'] == 'override' && s.clear_bssid === '1')
		out.bssid = '';
	return out;
}

function merge(base, patch) {
	let n = {
		priority: 50, bands: ['5g', '2g'], hidden: false, mlo: false,
		bssid: '', key: '', ...base, ...patch
	};
	if (type(n.bssid) == 'string')
		n.bssid = lc(n.bssid);
	// Only inherit a credential for the very same network, including when
	// reading an override edited outside LuCI.
	if (n.ssid !== base.ssid || n.encryption !== base.encryption || n.bssid !== base.bssid) {
		if (!exists(patch, 'key'))
			n.key = '';
		if (!exists(patch, 'eap'))
			delete n.eap;
	}
	if (!exists(n, 'auto_connect') ||
	    (!exists(patch, 'auto_connect') && n.encryption === 'none' && base.encryption !== 'none'))
		n.auto_connect = n.encryption !== 'none';
	return n;
}

function clean(s) {
	return type(s) == 'string' && index(s, '\x00') < 0 && !match(s, /[[:cntrl:]]/);
}

function validate(n) {
	if (!clean(n.ssid) || !length(n.ssid) || length(n.ssid) > 32)
		return 'invalid_ssid';
	if (index(['none', 'psk2', 'sae', 'sae-mixed'], n.encryption) < 0 && !eap.enterprise(n.encryption))
		return 'invalid_encryption';
	if (!clean(n.bssid) || (n.bssid !== '' &&
	    (!match(n.bssid, /^[0-9a-f][02468ace](:[0-9a-f]{2}){5}$/) ||
	     n.bssid == '00:00:00:00:00:00')))
		return 'invalid_bssid';
	if (type(n.priority) != 'int' || n.priority < 0 || n.priority > 1000)
		return 'invalid_priority';
	for (let k in FLAGS)
		if (type(n[k]) != 'bool')
			return 'invalid_data';
	if (type(n.bands) != 'array' || !length(n.bands) || length(n.bands) > 3)
		return 'invalid_bands';
	for (let i, band in n.bands)
		if (index(['2g', '5g', '6g'], band) < 0 || index(n.bands, band) != i ||
		    (band == '6g' && !(n.encryption in ['sae', 'wpa3'])))
			return 'invalid_bands';
	if (n.mlo && (length(n.bands) != 2 || index(n.bands, '5g') < 0 || index(n.bands, '6g') < 0))
		return 'invalid_mlo';
	if (!clean(n.key))
		return 'invalid_key';
	if (eap.enterprise(n.encryption))
		return n.key !== '' ? 'invalid_key' : eap.validate(n.eap);
	if (exists(n, 'eap'))
		return 'invalid_eap';
	if (n.encryption === 'none')
		return n.key === '' ? null : 'invalid_key';
	if (!length(n.key))
		return 'key_required';
	if (length(n.key) < 8 || (length(n.key) > 63 &&
	    !(n.encryption === 'psk2' && match(n.key, /^[0-9a-fA-F]{64}$/))))
		return 'invalid_key';
	return null;
}

// An ID identifies a declared section, not an SSID. Also bind edits to its
// original identity. Changing a password alone must not invalidate edits.
function identity(n) {
	let binding = [n.ssid, n.encryption, n.bssid];
	if (n.eap)
		push(binding, n.eap.eap_type, n.eap.auth, n.eap.domain_match, n.eap.ca_cert);
	return sha256(sprintf('%J', binding));
}

function inspect() {
	let c = cursor(CONFIG, '/tmp/.uci', '', { strict: true, print_errors: false });
	let policy = read(c, 'wisp'), local = read(c, LOCAL);
	let main = local.main ?? {}, managed = !!policy.main;
	check(!length(policy) || policy.main?.['.type'] == 'wisp');
	check(!local.main || main['.type'] == 'wisp');
	let default_mode = managed ? (policy.main.mode ?? 'auto') : 'wired';
	let mode = main.mode ?? default_mode;
	check(index(MODES, default_mode) >= 0 && index(MODES, mode) >= 0);
	let state = {
		enabled: managed ? flag(policy.main.enabled) : !!main.mode,
		managed, mode, default_mode, mode_overridden: !!main.mode,
		paused: flag(main.paused ?? '0'), selected: '', networks: []
	};
	let bases = {}, items = {};
	for (let name, s in policy) {
		if (s['.type'] != 'uplink')
			continue;
		check(!s['.anonymous'] && length(bases) < LIMIT);
		let id = 'managed_' + name, base = merge({}, options(s)), edit = local[id];
		check(!validate(base));
		bases[id] = base;
		let overridden = edit?.['.type'] == 'override' && edit.origin === identity(base);
		let n = merge(base, overridden ? options(edit) : {});
		check(!validate(n));
		items[id] = {
			...n, id, source: 'managed', overridden,
			disabled: overridden && flag(edit.disabled ?? '0')
		};
	}
	let count = 0;
	for (let id, s in local) {
		if (s['.type'] != 'uplink')
			continue;
		check(match(id, /^local_[0-9]+$/) && ++count <= LIMIT);
		let n = merge({}, options(s));
		check(!validate(n));
		items[id] = { ...n, id, source: 'local', overridden: false, disabled: false };
	}
	for (let id, n in items) {
		n.has_key = !!n.key;
		push(state.networks, n);
		if (state.enabled && !state.paused && !n.disabled &&
		    main.selected === id && main.selected_for === identity(n))
			state.selected = id;
	}
	return { c, local, bases, items, count, state };
}

export function load() {
	try {
		return inspect().state;
	}
	catch (e) {
		return {
			enabled: false, managed: true, mode: 'wired', default_mode: 'wired',
			mode_overridden: false, paused: false, selected: '', networks: [],
			error: 'config_error'
		};
	}
}

// Explicit allowlist. Neither configuration objects nor runtime metadata
// from the service are suitable for direct serialization to LuCI.
export function summary(catalog) {
	let out = { networks: [] };
	for (let k in ['enabled', 'managed', 'mode', 'default_mode', 'mode_overridden', 'paused', 'selected'])
		out[k] = catalog[k];
	if (catalog.error === 'config_error')
		out.error = 'config_error';
	for (let n in catalog.networks) {
		let row = {};
		for (let k in ['id', 'source', 'overridden', 'disabled', 'has_key', ...FIELDS])
			row[k] = n[k];
		if (n.eap)
			row.eap = eap.describe(n.eap);
		push(out.networks, row);
	}
	return out;
}

function replace_section(c, name, kind, values) {
	if (c.get(LOCAL, name))
		check(c.delete(LOCAL, name));
	if (!values)
		return;
	check(c.set(LOCAL, name, kind));
	for (let k, v in values) {
		if (v === '' || v === null)
			continue;
		if (type(v) == 'bool')
			v = v ? '1' : '0';
		else if (type(v) == 'int')
			v = '' + v;
		check(c.set(LOCAL, name, k, v));
	}
}

function persist(ctx, main, id, values) {
	let path = CONFIG + '/' + LOCAL, st = fs.lstat(path), c = ctx.c;
	if (!st) {
		let f = fs.open(path, 'wx', 0600);
		check(f);
		f.close();
		check(c.load(path));
	}
	else if (st.mode != 0600)
		check(fs.chmod(path, 0600));

	replace_section(c, 'main', 'wisp', main);
	if (id)
		replace_section(c, id, ctx.bases[id] ? 'override' : 'uplink', values);
	// Absolute loads make libuci commit directly via mkstemp, fsync and rename.
	check(c.commit(LOCAL));
}

// Keep only local differences. A managed password never gets copied into
// the mutable package when the user edits an unrelated field.
function changes(n, base, has_local_key, has_local_eap) {
	let out = {};
	for (let k in FIELDS)
		if (!base || sprintf('%J', base[k]) != sprintf('%J', n[k]) ||
		    (k == 'auto_connect' && base.encryption !== n.encryption))
			out[k] = n[k];
	// A future policy change must not pair a local MLO setting with
	// incompatible bands, or a local security type with a 6 GHz band.
	if (base && (exists(out, 'bands') || exists(out, 'mlo') || exists(out, 'encryption'))) {
		out.bands = n.bands;
		out.mlo = n.mlo;
	}
	if (base && out.bssid === '')
		out.clear_bssid = true;
	if (n.key && (!base || has_local_key))
		out.key = n.key;
	if (n.eap && (!base || has_local_eap))
		out = { ...out, ...n.eap };
	if (base && !length(out))
		return null;
	if (base)
		out.origin = identity(base);
	return out;
}

function failure(error) {
	return { ok: false, error };
}

function valid_id(id) {
	return clean(id) && match(id, /^(managed_[A-Za-z0-9_]+|local_[0-9]+)$/);
}

// Only the authenticated reveal RPC may request one effective personal key.
// Re-read the committed catalog in case the network changed since the edit
// dialog opened. Never expose a shadowed preset or any part of an EAP profile.
export function reveal(id, ssid, encryption, bssid) {
	try {
		let item = valid_id(id) ? inspect().items[id] : null;
		if (item && !item.disabled && !item.eap && item.key &&
		    item.encryption in ['psk2', 'sae', 'sae-mixed'] &&
		    item.ssid === ssid && item.encryption === encryption && item.bssid === bssid)
			return { ok: true, key: item.key };
	}
	catch (e) {}
	return failure('key_unavailable');
}

function apply(ctx, action, id, data) {
	let state = ctx.state, base = ctx.bases[id], item = ctx.items[id];
	let main = {
		serial: ctx.local.main?.serial, mode: ctx.local.main?.mode,
		paused: state.paused, selected: state.selected,
		selected_for: state.selected ? ctx.local.main.selected_for : ''
	};
	let edit = '', values = null;
	if (index(['save', 'remove', 'reset', 'connect', 'disconnect', 'resume', 'mode'], action) < 0)
		return failure('invalid_action');
	if (type(data) != 'object')
		return failure('invalid_data');
	if (index(['save', 'remove', 'reset', 'connect'], action) >= 0) {
		if (id !== '' || action != 'save') {
			if (!valid_id(id))
				return failure('invalid_id');
			if (!item)
				return failure('not_found');
		}
	}
	else if (id !== '')
		return failure('invalid_id');

	if (action == 'save') {
		if (item?.disabled)
			return failure('disabled');
		for (let k in data)
			if (k != 'key' && k != 'eap' && index(FIELDS, k) < 0)
				return failure('invalid_data');
		let n = merge(item ?? {}, data), error = validate(n);
		if (error)
			return failure(error);
		if (!item) {
			if (ctx.count >= LIMIT)
				return failure('limit_reached');
			let serial = int(main.serial ?? '0') + 1;
			check(serial > 0 && serial <= 2147483647);
			while (ctx.local['local_' + serial])
				serial++;
			id = 'local_' + serial;
			main.serial = serial;
		}
		edit = id;
		let prior = item?.overridden ? ctx.local[id] : {};
		values = changes(n, base, exists(data, 'key') || !!prior.key, exists(data, 'eap') || !!prior.eap_type);
		if (main.selected === id)
			main.selected_for = identity(n);
	}
	else if (action == 'remove' || action == 'reset') {
		if (action == 'reset' && !base)
			return failure('invalid_id');
		edit = id;
		if (base && action == 'remove')
			values = { origin: identity(base), disabled: true };
		if (main.selected === id)
			main.selected = main.selected_for = '';
	}
	else if (action == 'connect') {
		if (item.disabled || (state.managed && !state.enabled))
			return failure('disabled');
		if (!state.enabled)
			main.mode = 'auto';
		main.selected = id;
		main.selected_for = identity(item);
		main.paused = false;
	}
	else {
		if (action == 'mode') {
			if (data.mode !== 'default' && index(MODES, data.mode) < 0)
				return failure('invalid_mode');
			if (state.managed && !state.enabled && data.mode !== 'default')
				return failure('disabled');
			main.mode = data.mode === 'default' ? '' : data.mode;
		}
		main.selected = main.selected_for = '';
		main.paused = action == 'disconnect';
	}

	persist(ctx, main, edit, values);
	return { ok: true, id };
}

// The caller serializes changes. Never propagate raw UCI errors to RPC.
export function change(action, id, data) {
	let ctx;
	try {
		ctx = inspect();
	}
	catch (e) {
		return failure('config_error');
	}
	try {
		return apply(ctx, action, id ?? '', data ?? {});
	}
	catch (e) {
		return failure('write_failed');
	}
}
