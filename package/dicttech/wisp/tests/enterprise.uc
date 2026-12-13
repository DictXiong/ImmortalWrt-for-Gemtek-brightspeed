// SPDX-License-Identifier: GPL-2.0-only
'use strict';

import * as fs from 'fs';
import { load, summary, change } from 'wisp.catalog';
import { attach, detach } from 'wisp.link';
import { generate } from 'wifi.supplicant';

function check(ok, operation) {
	if (!ok)
		die('FAIL ' + operation);
}

let request = json(fs.stdin.read('all'));
let result = change('save', '', request);
check(result.ok, result.error ?? 'save');
let state = load(), n = state.networks[0], service;
check(n && n.eap && n.id == result.id, 'load');
check(fs.stat('./etc/config/wisp_local')?.mode == 0600, 'catalog permissions');

let bus = {
	call: function(obj, method, args) {
		if (obj == 'service' && method == 'set_data')
			service = args.data;
	}
};
let radios = { '2g': { name: 'low', index: 0 }, '5g': { name: 'unit', index: 1 }, '6g': { name: 'high', index: 2 } };
check(attach(bus, { n, band: n.bands[0] }, radios), 'attach');
check(fs.stat('./var/run/wisp/credential')?.mode == 0600, 'credential permissions');
let exported = sprintf('%J', [summary(state), service]);
for (let field in ['identity', 'anonymous_identity', 'password', 'ca_cert', 'client_cert', 'private_key', 'private_key_passwd'])
	if (n.eap[field])
		check(index(exported, n.eap[field]) < 0 && index(exported, '"' + field + '"') < 0, 'public data');

let band = n.bands[0], sta = service['wifi-iface'][radios[band].name].wisp_uplink;
let phy = { wiphy_bands: [{ freqs: [{ freq: 2412 }] }, { freqs: [{ freq: 5220 }] },
	null, { freqs: [{ freq: 6135 }] }] };
let output = [], entry = generate(output, { phy, config: { band, htmode: 'HE80' } }, sta);
check(length(output) == 1 && entry.iface == 'wisp0', 'generate');
check(fs.stat(entry.config).mode == 0640, 'supplicant permissions');
let body = fs.readfile(entry.config);
check(detach(bus) && !fs.stat(entry.config) && !fs.stat('./var/run/wisp/credential'), 'cleanup');
// Only the private test harness reads this stream.
print(body);
