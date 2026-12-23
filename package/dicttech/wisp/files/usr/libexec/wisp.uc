#!/usr/bin/ucode
// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as ubus from 'ubus';
import * as loop from 'uloop';
import * as fs from 'fs';
import * as catalog from 'wisp.catalog';
import * as policy from 'wisp.policy';
import * as link from 'wisp.link';
import { survey } from 'wisp.scan';
import { prepare, vpn_interface } from 'wisp.setup';

loop.init();
const rpc = ubus.connect(), bus = ubus.connect();
const now = link.now;
const started = now();
let cfg, setup, vpn, timer, active, wireless, wired, scan, cache;
let wait_wired = started + 12;
let error = '', attempt = 0, blocked = {}, next_attempt = 0;
let state = 'idle', via = 'none', message = '', vpn_refresh = false;
let probing = {}, stopping = false;

function show(s, uplink, msg) {
	state = s;
	via = uplink;
	message = msg ?? '';
}

// The ordinary WISP operator ACL grants no access to saved credentials.
// Authenticate the transport session again for each reveal, including calls
// made directly on ubus. The UI capability alone is never authorization.
function can_reveal(sid) {
	if (type(sid) != 'string' || !match(sid, /^[0-9a-f]{32}$/) || sid == '00000000000000000000000000000000')
		return false;
	try {
		let user = bus.call('session', 'get', { ubus_rpc_session: sid, keys: ['username'] });
		return user?.values?.username === 'root' && bus.call('session', 'access', {
			ubus_rpc_session: sid, scope: 'ubus', object: 'wisp', 'function': 'reveal'
		})?.access === true;
	}
	catch (e) {
		return false;
	}
}

function status(req) {
	let station = active ? link.station() : null;
	let linkinfo = via == 'wireless' ? wireless : via == 'wired' ? wired : null;
	return {
		ok: true, ...catalog.summary(cfg), state, uplink: via, message,
		can_reveal: can_reveal(req.args.ubus_rpc_session),
		current: active?.n.id ?? '', ssid: active?.n.ssid ?? '',
		bssid: station?.bssid ?? '', frequency: station?.frequency ?? 0,
		signal: station?.signal ?? 0, links: station?.links ?? [],
		ipv4: linkinfo?.ipv4 ?? '', ipv6: linkinfo?.ipv6 ?? '',
		portal: state == 'portal',
		vpn: vpn ? !!link.interface_status(bus, vpn).up : false
	};
}

function schedule(ms) {
	if (!stopping)
		timer.set(ms);
}

function finish_scan(output) {
	let req = scan?.req, band = scan?.band;
	scan = null;
	if (output.ok)
		cache = { time: now(), results: output.results };
	if (req) {
		if (output.ok)
			output = { ok: true, results: filter(output.results, c => c.band == band) };
		req.reply(output);
	} else if (!output.ok) {
		error = output.error;
		next_attempt = now() + 15;
	}
	schedule(10);
}

function start_scan(band, req) {
	if (scan)
		return { ok: false, error: 'busy' };
	let dev = link.scan_device(bus, setup?.radios?.[band]?.name);
	if (!dev)
		return { ok: false, error: 'radio_unavailable' };
	// Waiting for nl80211 off-channel scan results can take ten seconds
	// on a tri-band wiphy. Keep both rpcd and the policy loop responsive.
	let job;
	job = loop.task(() => {
		try {
			return survey(dev);
		} catch (e) {
			return { ok: false, error: 'scan_failed' };
		}
	}, output => {
		if (scan?.job === job)
			finish_scan(output);
	});
	if (!job)
		return { ok: false, error: 'busy' };
	if (req)
		req.defer();
	scan = { job, band, req, deadline: now() + 18 };
	return null;
}

function health(name, old) {
	let lease = link.leases(bus, name);
	if (old?.since == null || old.device != lease.device || old.ipv4 != lease.ipv4 || old.ipv6 != lease.ipv6) {
		old = { ...lease, verdict: '', good: 0, bad: 0, next: now(), since: now() };
		delete probing[name];
	}
	old.conflict = lease.conflict;
	let current = old;
	if (probing[name] && now() > current.next + 12)
		delete probing[name];
	if (current.device && !current.conflict && !probing[name] && now() >= current.next) {
		current.next = now();
		let job;
		job = loop.task(() => {
			try {
				return link.probe(lease);
			} catch (e) {
				return 'offline';
			}
		}, result => {
			if (probing[name] !== job)
				return;
			delete probing[name];
			current.verdict = result;
			current.good = result == 'online' ? current.good + 1 : 0;
			current.bad = result == 'online' ? 0 : current.bad + 1;
			current.next = now() + (current.good >= 2 ? 30 : current.bad > 2 ? 15 : 5);
			schedule(20);
		});
		if (job)
			probing[name] = job;
	}
	return current;
}

function release() {
	if (active?.connected) {
		vpn_refresh = true;
		if (active.suppressed)
			wait_wired = now() + 10;
	}
	link.wired(bus, false);
	delete probing.wwan;
	wireless = null;
	active = null;
	if (!link.detach(bus))
		error = 'setup_failed';
}

function forget(reason) {
	// Keep a failing network from constantly taking the downstream radio
	// away from its local APs. Other bands and presets remain eligible.
	blocked[active.id] = now() + min(600, 60 * (1 << min(attempt++, 3)));
	error = reason;
	next_attempt = now() + 5;
	release();
}

function reload() {
	cfg = catalog.load();
	error = cfg.error ?? '';
	attempt = next_attempt = 0;
	blocked = {};
	setup = vpn = null;
	try {
		vpn = cfg.managed ? vpn_interface() : null;
		if (policy.wanted(cfg)) {
			setup = prepare(cfg.managed, bus);
			error = setup.error ?? '';
		}
	} catch (e) {
		error = 'setup_failed';
	}
	if (active && (!setup?.radios ||
	    !length(filter(policy.eligible(cfg), n => policy.fingerprint(n) == policy.fingerprint(active.n)))))
		release();
	schedule(10);
}

function reconnect_vpn() {
	if (!vpn_refresh)
		return;
	vpn_refresh = false;
	if (!vpn)
		return;
	// A netifd OpenVPN interface pins its peer to the old gateway.
	// Rebind only the interface explicitly declared by the gateway.
	let name = vpn;
	if (link.interface_status(bus, name).autostart) {
		bus.call('network.interface.' + name, 'down');
		bus.call('network.interface.' + name, 'up');
	}
}

function fallback() {
	if (wired?.device && wired.verdict != 'offline') {
		if (wired.verdict == 'online')
			reconnect_vpn();
		show(wired.verdict == 'portal' ? 'portal' : 'wired', 'wired', error);
	} else {
		show(error ? 'error' : 'offline', wired?.device ? 'wired' : 'none', error || 'wired_down');
	}
}

function associate() {
	let choices = policy.eligible(cfg);
	if (!length(choices) || now() < next_attempt) {
		fallback();
		return;
	}
	for (let id, until in blocked)
		if (until <= now())
			delete blocked[id];
	if (scan) {
		show('connecting', wired.device ? 'wired' : 'none');
		return;
	}
	if (!cfg.selected && (!cache || now() - cache.time > 40)) {
		let result = start_scan(choices[0].bands[0]);
		if (result?.error) {
			error = result.error;
			next_attempt = now() + 15;
			fallback();
		} else {
			show('connecting', wired.device ? 'wired' : 'none');
		}
		return;
	}
	let candidate = policy.choose(cfg, setup.radios, cache?.results ?? [], blocked);
	if (!candidate) {
		if (!error)
			error = 'not_found';
		next_attempt = now() + 30;
		cache = null;
		fallback();
		return;
	}
	if (!link.attach(bus, candidate, setup.radios)) {
		error = 'setup_failed';
		next_attempt = now() + 30;
		release();
		fallback();
		return;
	}
	error = '';
	active = { ...candidate, since: now(), connected: false, carrier: false, suppressed: false };
	show('connecting', wired.device ? 'wired' : 'none');
}

function step() {
	if (scan && now() > scan.deadline)
		finish_scan({ ok: false, error: 'timeout' });
	if (!policy.wanted(cfg) || !setup?.radios) {
		if (active)
			release();
		wired = link.leases(bus, 'wan');
		if (wired.device)
			reconnect_vpn();
		show(error ? 'error' : cfg.paused ? 'paused' : !cfg.enabled ? 'disabled' :
			wired.device ? 'wired' : 'offline', wired.device ? 'wired' : 'none', error);
		return;
	}

	let forced = policy.force_wifi(cfg);
	wired = health('wan', wired);
	if (!forced) {
		if (active?.suppressed) {
			active.suppressed = false;
			link.wired(bus, false);
		}
		// Wait for DHCP on boot. In auto mode fail over after two failed
		// probes, and fail back only after two independent successes.
		if (!active && ((wired.device && wired.bad < 2) ||
		    (!wired.device && now() < wait_wired))) {
			if (wired.good >= 2)
				error = '';
			fallback();
			return;
		}
		if (active && wired.good >= 2) {
			error = '';
			vpn_refresh = true;
			release();
			fallback();
			return;
		}
	}
	if (!active) {
		associate();
		return;
	}
	wireless = health('wwan', wireless);
	if (wireless.conflict) {
		forget('subnet_conflict');
		fallback();
		return;
	}
	let carrier = trim(fs.readfile('/sys/class/net/wisp0/carrier') ?? '') == '1';
	// A captive network can block both DNS and HTTP until sign-in.
	// Only association and the lease determine whether to keep the STA.
	let ready = carrier && wireless.device;
	let drops = int(fs.readfile('/sys/class/net/wisp0/carrier_down_count') ?? '0');
	let auth_error = active.n.eap && !carrier && !active.connected ? link.authentication_error(bus) : null;
	let failure = auth_error || policy.progress(active, now(), carrier, drops, ready);
	if (failure) {
		forget(failure);
		fallback();
		return;
	}
	if (!ready) {
		show('connecting', wired.device ? 'wired' : 'none');
		return;
	}
	if (!active.connected || (forced && !active.suppressed)) {
		active.connected = true;
		attempt = 0;
		vpn_refresh = true;
	}
	// DHCPv6 RA metrics are set by odhcp6c, independently of the
	// interface metric. A failed wired WAN may still receive RAs and
	// keep a stale host route to the VPN endpoint. Leave the DHCPv4
	// client running for automatic failback.
	if (!link.wired(bus, forced, !!wireless.ipv6)) {
		forget('setup_failed');
		fallback();
		return;
	}
	active.suppressed = forced;
	if (wireless.verdict == 'online')
		reconnect_vpn();
	if (wireless.verdict == 'offline')
		show('limited', 'wireless', 'no_internet');
	else
		show(wireless.verdict || 'connecting', 'wireless');
}

function tick() {
	try {
		step();
	} catch (e) {
		// Do not log exception arguments. They may contain credentials.
		warn('WISP policy failed at line ' + e.stacktrace?.[0]?.line + '\n');
		show('error', 'none', 'setup_failed');
		release();
		next_attempt = now() + 30;
	}
	schedule(policy.wanted(cfg) || scan || vpn_refresh ? 2000 : 15000);
}

function stop() {
	stopping = true;
	release();
	loop.end();
}

timer = loop.timer(0, tick);
let signals = [loop.signal('SIGHUP', reload), loop.signal('SIGTERM', stop), loop.signal('SIGINT', stop)];
// A single event loop owns UCI writes. Children only scan or probe and
// report back through uloop; no other worker can change the uplink.
// uhttpd adds the authenticated session after ACL checks. ucode's
// strict ubus argument validation rejects even this transport field
// unless declared. Never forward it to catalog or include it in replies.
const transport = { ubus_rpc_session: '' };
const api = rpc.publish('wisp', {
	status: { args: transport, call: status },
	reveal: { args: { ...transport, id: '', ssid: '', encryption: '', bssid: '' }, call: function(req) {
		let a = req.args;
		if (!can_reveal(a.ubus_rpc_session))
			return { ok: false, error: 'key_unavailable' };
		return catalog.reveal(a.id, a.ssid, a.encryption, a.bssid);
	} },
	scan: { args: { ...transport, band: '' }, call: function(req) {
		if (!(req.args.band in ['2g', '5g', '6g']))
			return { ok: false, error: 'invalid_bands' };
		let result = start_scan(req.args.band, req);
		if (result)
			return result;
	} },
	change: { args: { ...transport, action: '', id: '', data: {} }, call: function(req) {
		let result = catalog.change(req.args.action, req.args.id, req.args.data);
		if (result.ok)
			reload();
		return result;
	} }
});
if (!api)
	die('Cannot register WISP service');
release();
reload();
loop.run();
