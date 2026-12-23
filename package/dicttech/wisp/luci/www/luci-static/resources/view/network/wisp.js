// SPDX-License-Identifier: GPL-2.0-only
'use strict';
'require view';
'require rpc';
'require ui';
'require poll';

const status = rpc.declare({ object: 'wisp', method: 'status' });
const reveal = rpc.declare({
	object: 'wisp', method: 'reveal', params: ['id', 'ssid', 'encryption', 'bssid'], nobatch: true
});
const scan = rpc.declare({ object: 'wisp', method: 'scan', params: ['band'], nobatch: true });
const change = rpc.declare({ object: 'wisp', method: 'change', params: ['action', 'id', 'data'], nobatch: true });

const modes = { auto: _('Automatic'), wired: _('Wired only'), wireless: _('Prefer wireless') };
const bands = { '5g': '5 GHz', '2g': '2.4 GHz', '6g': '6 GHz' };
const security = {
	psk2: 'WPA2-PSK', 'sae-mixed': 'WPA2/WPA3', sae: 'WPA3-SAE',
	wpa2: 'WPA2-Enterprise', 'wpa3-mixed': 'WPA2/WPA3-Enterprise', wpa3: 'WPA3-Enterprise', none: _('Open')
};
const enterprise = value => ['wpa2', 'wpa3', 'wpa3-mixed'].includes(value);
const sixGHz = value => ['sae', 'wpa3'].includes(value);
const verificationOff = _('Server verification off');
const states = {
	disabled: _('Disabled'), wired: _('Wired'), connecting: _('Connecting…'), online: _('Online'),
	portal: _('Sign-in required'), offline: _('Offline'), idle: _('Idle'), error: _('Connection error'),
	paused: _('Wireless paused'), limited: _('Limited connectivity')
};
const errors = {
	auth_failed: _('802.1X authentication failed. Check the EAP method and credentials.'),
	certificate_failed: _('Server certificate rejected. Check the server name, trusted CA and router clock.'),
	timeout: _('The connection timed out.'),
	conflict: _('The upstream network conflicts with the current configuration.'),
	unstable: _('The wireless uplink keeps disconnecting.'),
	no_address: _('The upstream network did not assign an address.'),
	no_internet: _('The upstream network has no Internet access.'),
	radio_unavailable: _('The requested radio is unavailable.'),
	setup_failed: _('Unable to configure the wireless uplink.'),
	subnet_conflict: _('The upstream subnet overlaps a local network. Choose a different network.'),
	radio_busy: _('The radio is busy. Try again shortly.'),
	wired_down: _('The wired uplink is unavailable.'),
	invalid_action: _('This operation is not supported.'),
	invalid_id: _('Invalid network identifier.'),
	invalid_data: _('Check the network settings and try again.'),
	invalid_mode: _('Select an uplink mode.'),
	invalid_ssid: _('Enter a network name of 1–32 bytes.'),
	invalid_encryption: _('Unsupported security type.'),
	eap_required: _('Enter the complete 802.1X credentials for this network.'),
	invalid_eap: _('Check the EAP method and inner authentication.'),
	invalid_trust: _('Choose a server trust option and check the certificate settings.'),
	invalid_domain: _('Enter the full DNS name of the authentication server.'),
	invalid_ca: _('Use system CAs or choose a valid CA certificate.'),
	invalid_identity: _('Enter a valid identity of 1–253 bytes.'),
	invalid_client: _('Check the client certificate, private key and passphrase.'),
	invalid_password: _('Enter a password of 1–253 bytes.'),
	invalid_file: _('Choose a readable file up to 12 KiB.'),
	invalid_key: _('Use 8–63 bytes for the password. WPA2-PSK also accepts 64 hexadecimal digits.'),
	key_required: _('Enter the password for this network.'),
	key_unavailable: _('Unable to show the saved password. Check your permissions or reopen the network.'),
	invalid_bands: _('Select at least one band. 6 GHz requires WPA3-SAE or WPA3-Enterprise.'),
	invalid_mlo: _('MLO requires 5 and 6 GHz with WPA3-SAE or WPA3-Enterprise.'),
	invalid_bssid: _('Enter a valid BSSID or turn off access point locking.'),
	invalid_priority: _('Enter an integer between 0 and 1000.'),
	not_found: _('The network no longer exists. Refresh the page.'),
	disabled: _('Wireless uplink is disabled.'),
	config_error: _('Unable to read the uplink configuration.'),
	write_failed: _('Unable to save the changes.'),
	limit_reached: _('The network list is full. Forget a local network first.'),
	scan_failed: _('Scan failed. Try a different band.'),
	busy: _('The router is busy. Try again shortly.'),
	rpc_error: _('Unable to reach the uplink service. Check your connection to the router.')
};

function problem(code) {
	return Object.hasOwn(errors, code) ? errors[code] : _('The uplink service could not complete this operation.');
}

function button(label, click, style) {
	return E('button', {
		type: 'button', 'class': 'btn cbi-button' + (style ? ' cbi-button-' + style : ''), click
	}, [label]);
}

function select(choices, value, name) {
	const input = E('select', { 'aria-label': name }, Object.keys(choices).map(k =>
		E('option', { value: k }, [choices[k]])));
	input.value = value;
	return input;
}

function group(children, style = '') {
	return E('div', { 'class': 'wisp-group ' + style }, children);
}

function errorBox() {
	return E('div', { 'class': 'wisp-error', role: 'alert' });
}

function note(text) {
	return E('div', { 'class': 'wisp-note' }, [text]);
}

// Keep SSIDs, BSSIDs and addresses as text nodes. LuCI treats bare string children as HTML.
function ssid(name) {
	return E('bdi', { 'class': 'wisp-ssid' }, [name || _('Hidden network')]);
}

function signal(dbm) {
	if (!Number.isFinite(dbm) || dbm >= 0)
		return null;
	const level = dbm > -55 ? 4 : dbm > -67 ? 3 : dbm > -78 ? 2 : 1;
	return E('span', { 'class': 'wisp-signal' }, [
		E('span', { 'aria-hidden': 'true' }, [1, 2, 3, 4].map(n =>
			E('i', { 'class': n <= level ? 'active' : '' }))),
		dbm + ' dBm'
	]);
}

function locked(container, task) {
	const inputs = container.querySelectorAll('button:enabled, input:enabled, select:enabled');
	inputs.forEach(i => i.disabled = true);
	container.setAttribute('aria-busy', 'true');
	return task().finally(() => {
		inputs.forEach(i => i.disabled = false);
		container.removeAttribute('aria-busy');
	});
}

function closeModal() {
	const form = document.querySelector('.wisp-modal .wisp-form');
	if (form) {
		form.dispatchEvent(new Event('wisp-close'));
		for (const input of form.querySelectorAll('input'))
			input.value = '';
	}
	ui.hideModal();
}

function cancel() {
	return button(_('Cancel'), closeModal);
}

function enterpriseForm(saved, field, check) {
	const replace = check(_('Replace 802.1X credentials'), false);
	const description = saved ? note(['EAP-' + saved.eap_type.toUpperCase(), saved.auth,
		saved.domain_match, saved.verify_server === false ? verificationOff :
			saved.custom_ca ? _('Custom CA') : _('System CAs')].filter(Boolean).join(' · ')) : null;
	const stored = E('div', {}, [description, replace.label]);
	const method = select({ peap: 'PEAP / MSCHAPv2', ttls: 'EAP-TTLS', tls: 'EAP-TLS' },
		saved?.eap_type || 'peap', _('EAP method'));
	const inner = select({ MSCHAPV2: 'MSCHAPv2', PAP: 'PAP', 'EAP-MSCHAPV2': 'EAP-MSCHAPv2' },
		saved?.auth || 'MSCHAPV2', _('Inner authentication'));
	const phase2 = field(_('Inner authentication'), inner);
	const text = (options = {}) => E('input', { type: 'text', autocomplete: 'off',
		autocapitalize: 'off', spellcheck: 'false', ...options });
	const file = () => E('input', { type: 'file' });
	const identity = text({ placeholder: _('Username') }), anonymous = text();
	const domain = text({ value: saved?.domain_match || '', placeholder: 'radius.example.org' });
	const trust = select({
		system: _('System CAs'), custom: _('Custom CA'), insecure: _('Skip verification (insecure)')
	}, saved?.verify_server === false ? 'insecure' : saved?.custom_ca ? 'custom' : 'system', _('Server trust'));
	const server = E('div', { 'class': 'wisp-fields' }, [
		field(_('Authentication server name'), domain),
		note(_('Enter the exact DNS name on the server certificate, as supplied by the network operator.'))
	]);
	const warning = E('div', { 'class': 'wisp-warning', 'aria-live': 'polite' });
	const ca = file(), cert = file(), key = file();
	const caField = field(_('CA certificate'), ca);
	const client = E('div', { 'class': 'wisp-fields' }, [
		field(_('Client certificate'), cert), field(_('Client private key'), key)
	]);
	const hint = note(_('Choose PEM or DER files up to 12 KiB each. Use a trusted connection to the router.'));
	const inputs = E('div', { 'class': 'wisp-fields' }, [
		field(_('EAP method'), method), phase2,
		field(_('Identity'), identity), field(_('Anonymous identity (optional)'), anonymous),
		field(_('Server trust'), trust), warning, server, caField, client, hint
	]);
	const panel = E('div', { 'class': 'wisp-fields wisp-enterprise' }, [stored, inputs]);
	let sameNetwork = true;
	function update(enabled, unchanged) {
		// Do not carry an opt-out over to a different SSID, BSSID or security mode.
		if (saved && sameNetwork && !unchanged && trust.value === 'insecure')
			trust.value = 'system';
		sameNetwork = unchanged;
		panel.hidden = !enabled;
		stored.hidden = !saved || !unchanged;
		inputs.hidden = !stored.hidden && !replace.box.checked;
		phase2.hidden = method.value !== 'ttls';
		server.hidden = trust.value === 'insecure';
		warning.hidden = !server.hidden;
		const risk = method.value === 'ttls' && inner.value === 'PAP' ?
			_('An unverified TTLS/PAP server can read your password.') :
			_('The router cannot verify the server identity. An impostor could collect your authentication data.');
		if (warning.textContent !== risk) warning.textContent = risk;
		caField.hidden = trust.value !== 'custom';
		client.hidden = method.value !== 'tls';
		hint.hidden = client.hidden && caField.hidden;
	}
	async function read(password, fail) {
		const bytes = s => new TextEncoder().encode(s).length;
		const valid = s => s.length && bytes(s) <= 253 && !/[\x00-\x1f\x7f]/.test(s);
		const eap = { eap_type: method.value, identity: identity.value };
		if (!valid(eap.identity)) return fail('invalid_identity', identity);
		if (anonymous.value) {
			if (!valid(anonymous.value)) return fail('invalid_identity', anonymous);
			eap.anonymous_identity = anonymous.value;
		}
		const files = [];
		if (trust.value === 'insecure') {
			eap.verify_server = false;
		}
		else {
			eap.domain_match = domain.value.trim();
			if (!valid(eap.domain_match) || !eap.domain_match.includes('.') || /^[.0-9]+$/.test(eap.domain_match) ||
			    !eap.domain_match.split('.').every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label)))
				return fail('invalid_domain', domain);
			if (trust.value === 'custom') files.push(['ca_cert', ca]);
			else if (trust.value === 'system') eap.ca_cert = 'system';
			else return fail('invalid_trust', trust);
		}
		if (method.value === 'tls') {
			files.push(['client_cert', cert], ['private_key', key]);
			if (password.value) {
				if (!valid(password.value)) return fail('invalid_password', password);
				eap.private_key_passwd = password.value;
			}
		}
		else {
			eap.auth = method.value === 'ttls' ? inner.value : 'MSCHAPV2';
			if (!valid(password.value)) return fail('invalid_password', password);
			eap.password = password.value;
		}
		for (const [name, input] of files) {
			const f = input.files[0];
			if (!f?.size || f.size > 12288) return fail('invalid_file', input);
			try {
				eap[name] = btoa(String.fromCharCode(...new Uint8Array(await f.arrayBuffer())));
			}
			catch {
				return fail('invalid_file', input);
			}
		}
		return eap;
	}
	return { panel, update, read, method, identity, replace: replace.box, active: () => !panel.hidden && !inputs.hidden };
}

// The editable input is only ever a replacement. Keep a retrieved key in a
// separate, short-lived preview so it cannot become a local override on save.
function passwordField(network, allowReveal, alert) {
	const attrs = { autocapitalize: 'off', autocorrect: 'off', spellcheck: 'false' };
	const input = E('input', { ...attrs, type: 'password', autocomplete: 'new-password', id: 'wisp-password' });
	const preview = E('input', { ...attrs, type: 'text', autocomplete: 'off', readonly: '', hidden: '', id: 'wisp-saved' });
	const label = E('label');
	const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
	icon.setAttribute('viewBox', '0 0 24 24');
	icon.setAttribute('aria-hidden', 'true');
	const path = document.createElementNS(icon.namespaceURI, 'path');
	icon.append(path);
	const eye = button(icon, toggle);
	eye.classList.add('wisp-eye');
	const field = E('div', { 'class': 'wisp-field' }, [
		label, E('div', { 'class': 'wisp-password' }, [input, preview, eye])
	]);
	let revision = 0, timer, pending = false, saved = false, tls = false;

	function draw() {
		const visible = !preview.hidden || input.type === 'text';
		const title = visible ? _('Hide password') :
			saved && !input.value ? _('Show saved password') : _('Show password');
		label.htmlFor = preview.hidden ? input.id : preview.id;
		label.textContent = !preview.hidden ? _('Saved password') :
			tls ? _('Private key passphrase (optional)') : _('Password');
		eye.title = title;
		eye.setAttribute('aria-label', title);
		eye.setAttribute('aria-pressed', String(visible));
		eye.disabled = pending;
		path.setAttribute('d', 'M2 12Q12 -3 22 12Q12 27 2 12Z M15 12a3 3 0 1 1-6 0a3 3 0 1 1 6 0' +
			(visible ? ' M3 3L21 21' : ''));
	}

	function hide() {
		revision++;
		pending = false;
		clearTimeout(timer);
		document.removeEventListener('visibilitychange', hide);
		window.removeEventListener('pagehide', hide);
		preview.value = '';
		preview.hidden = true;
		input.hidden = false;
		input.type = 'password';
		draw();
	}

	async function toggle() {
		if (!preview.hidden || input.type === 'text')
			return hide();
		document.addEventListener('visibilitychange', hide);
		window.addEventListener('pagehide', hide);
		if (!saved || input.value) {
			input.type = 'text';
			return draw();
		}
		const token = ++revision;
		pending = true;
		alert.textContent = '';
		draw();
		const result = await reveal(network.id, network.ssid, network.encryption, network.bssid).catch(() => null);
		if (revision !== token) return;
		if (!field.isConnected || document.hidden || input.value) return hide();
		if (!result?.ok || typeof result.key !== 'string' || !result.key) {
			alert.textContent = problem('key_unavailable');
			return hide();
		}
		pending = false;
		input.hidden = true;
		preview.hidden = false;
		preview.value = result.key;
		timer = setTimeout(hide, 30000);
		draw();
	}

	input.addEventListener('input', () => {
		if (pending || !preview.hidden || !input.value) hide();
		else draw();
	});
	function update(enabled, isTLS, keep) {
		tls = isTLS;
		saved = enabled && keep && allowReveal && !network.eap &&
			['sae', 'sae-mixed', 'psk2'].includes(network.encryption);
		field.hidden = !enabled;
		input.placeholder = tls ? '' : keep ? _('Blank keeps saved password') : _('Required');
		if (!saved && (pending || !preview.hidden)) hide();
		else draw();
	}
	return { input, field, hide, update };
}

function editor(network, found, canConnect, apply, canReveal = false) {
	const existing = !!network;
	const managed = existing && network.source === 'managed';
	const n = network || {
		ssid: found?.ssid || '', encryption: found?.encryption || 'psk2', priority: 50,
		auto_connect: found?.encryption !== 'none', hidden: !!found && !found.ssid, mlo: false, bssid: '',
		bands: found ? [found.band] : ['5g', '2g']
	};
	const name = E('input', { type: 'text', value: n.ssid, autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false' });
	const auth = select(security, n.encryption, _('Security'));
	const bssid = E('input', { type: 'text', value: found?.bssid || n.bssid, autocomplete: 'off',
		autocapitalize: 'off', spellcheck: 'false' });
	const priority = E('input', { type: 'number', min: 0, max: 1000, step: 1, value: n.priority });
	const alert = errorBox();
	const field = (label, input) => E('label', { 'class': 'wisp-field' }, [label, input]);
	const check = (label, checked) => {
		const box = E('input', { type: 'checkbox' });
		box.checked = checked;
		return { box, label: E('label', { 'class': 'wisp-check' }, [box, label]) };
	};
	const choices = Object.keys(bands).map(b => ({ band: b, ...check(bands[b], n.bands.includes(b)) }));
	const auto = check(_('Connect automatically'), n.auto_connect);
	const hidden = check(_('Hidden SSID'), n.hidden);
	const mlo = check(_('Multi-link operation (MLO)'), n.mlo);
	const lock = check(_('Lock to this access point'), !!n.bssid);
	const target = E('div', { 'class': 'wisp-target' }, [field(_('BSSID'), bssid), lock.label]);
	const showTarget = !!(found?.bssid || n.bssid);
	const lockedBSSID = () => lock.box.checked ? bssid.value.trim().toLowerCase() : '';
	const eap = enterpriseForm(n.eap, field, check);
	const keyField = passwordField(n, canReveal, alert);
	const password = keyField.input;
	for (const control of [auth, eap.method, eap.replace])
		control.addEventListener('change', () => { password.value = ''; keyField.hide(); });
	const openHint = note(_('Open networks have no password. Only enable automatic connections if you trust this network.'));
	auth.addEventListener('change', () => {
		if (auth.value === 'none') auto.box.checked = false;
	});
	const selected = () => choices.filter(c => c.box.checked).map(c => c.band);
	const unchanged = () => n.ssid === name.value && n.encryption === auth.value &&
		!!n.bssid === lock.box.checked && (n.bssid || '').toLowerCase() === lockedBSSID();
	const needsKey = () => !n.has_key || !unchanged();
	function update() {
		bssid.disabled = !lock.box.checked;
		bssid.placeholder = bssid.disabled ? _('Any access point') : '02:00:00:00:00:01';
		eap.update(enterprise(auth.value), unchanged());
		openHint.hidden = auth.value !== 'none';
		keyField.update(openHint.hidden && (!enterprise(auth.value) || eap.active()),
			eap.active() && eap.method.value === 'tls', !needsKey());
		const six = choices.find(c => c.band === '6g').box;
		six.disabled = !sixGHz(auth.value);
		if (six.disabled) six.checked = false;
		mlo.box.disabled = !six.checked || !selected().includes('5g') || selected().includes('2g');
		if (mlo.box.disabled) mlo.box.checked = false;
	}

	async function save(connect) {
		keyField.hide();
		const data = {
			ssid: name.value, encryption: auth.value, bssid: lockedBSSID(),
			priority: priority.valueAsNumber, auto_connect: auto.box.checked, hidden: hidden.box.checked,
			bands: selected(), mlo: mlo.box.checked
		};
		const bytes = value => new TextEncoder().encode(value).length;
		function fail(code, input) {
			alert.textContent = problem(code);
			const advanced = input.closest('details');
			if (advanced) advanced.open = true;
			input.focus();
		}
		if (!data.ssid || bytes(data.ssid) > 32)
			return fail('invalid_ssid', name);
		if (lock.box.checked && (!/^[0-9a-f][02468ace](:[0-9a-f]{2}){5}$/.test(data.bssid) || data.bssid === '00:00:00:00:00:00'))
			return fail('invalid_bssid', bssid);
		if (eap.active()) {
			let problemField;
			data.eap = await locked(form, () => eap.read(password, (code, input) => {
				problemField = [code, input];
			}));
			if (problemField) return fail(...problemField);
			if (!form.isConnected) return;
		}
		else if (data.encryption !== 'none' && !enterprise(data.encryption)) {
			if (needsKey() && !password.value)
				return fail('key_required', password);
			if (password.value) {
				const len = bytes(password.value);
				if ((len < 8 || len > 63) && !(data.encryption === 'psk2' && /^[a-f0-9]{64}$/i.test(password.value)))
					return fail('invalid_key', password);
				data.key = password.value;
			}
		}
		if (!data.bands.length)
			return fail('invalid_bands', choices[0].box);
		if (!Number.isInteger(data.priority) || data.priority < 0 || data.priority > 1000)
			return fail('invalid_priority', priority);
		if (existing) {
			// Send a sparse patch so new defaults still reach untouched fields.
			if (data.bands.length === n.bands.length && data.bands.every(b => n.bands.includes(b)))
				delete data.bands;
			for (const k of Object.keys(data)) {
				// A change to open security defaults to manual-only on the service.
				if (k === 'auto_connect' && auth.value === 'none' && n.encryption !== 'none') continue;
				if (data[k] === n[k]) delete data[k];
			}
			if (!Object.keys(data).length)
				return closeModal();
		}
		apply('save', n.id || '', data, alert, connect);
	}

	const form = E('div', { 'class': 'wisp-form', input: update }, [
		managed ? note(_('Changes are stored on this router. Restore defaults to remove all local changes.')) : null,
		field(_('Network name (SSID)'), name),
		field(_('Security'), auth),
		eap.panel,
		keyField.field,
		openHint,
		showTarget ? target : null,
		group([auto.label, hidden.label]),
		E('details', { 'class': 'wisp-advanced' }, [
			E('summary', {}, [_('Advanced settings')]),
			group(choices.map(c => c.label)),
			mlo.label,
			note(_('6 GHz requires WPA3-SAE or WPA3-Enterprise. For MLO, select only 5 and 6 GHz.')),
			showTarget ? null : target,
			field(_('Priority (higher first)'), priority)
		]),
		alert,
		group([
			cancel(),
			button(_('Save'), () => save(false), existing || !canConnect ? 'apply' : ''),
			!existing && canConnect ? button(_('Save and connect'), () => save(true), 'apply') : null
		], 'right')
	]);
	form.addEventListener('wisp-close', keyField.hide);
	update();
	ui.showModal(existing ? _('Edit network') : _('Add network'), [form], 'wisp-modal');
	if (name.value && eap.active()) eap.identity.focus();
	else (name.value && !keyField.field.hidden ? password : name).focus();
}

function scanner(add) {
	const band = select(bands, '5g', _('Frequency band'));
	const prompt = _('Filter by SSID or BSSID');
	const filter = E('input', { type: 'text', 'class': 'wisp-filter', inputmode: 'search', autocomplete: 'off',
		'aria-label': prompt, placeholder: prompt, spellcheck: 'false' });
	const message = E('div', { 'class': 'wisp-note', role: 'status' });
	const output = E('div', { 'class': 'wisp-results' });
	const start = button(_('Scan'), search, 'action');
	const controls = group([band, start]);
	ui.showModal(_('Nearby networks'), [
		controls, filter, message, output, group([cancel()], 'right')
	], 'wisp-modal');

	async function search() {
		filter.hidden = true;
		filter.value = '';
		filter.oninput = null;
		output.replaceChildren();
		message.textContent = _('Scanning…');
		await locked(controls, async () => {
			const result = await scan(band.value).catch(() => null);
			if (!result?.ok || !Array.isArray(result.results)) {
				message.textContent = problem(result?.error || 'rpc_error');
				return;
			}
			if (!result.results.length) {
				message.textContent = _('No networks found on this band.');
				return;
			}
			const rows = result.results.sort((a, b) => b.signal - a.signal);
			const items = rows.map(row => {
				const supported = Object.hasOwn(security, row.encryption) && (band.value !== '6g' || sixGHz(row.encryption));
				return group([
					E('div', { 'class': 'wisp-description' }, [
						group([ssid(row.ssid), signal(row.signal)]),
						note([row.bssid, _('Channel') + ' ' + row.channel,
							supported ? security[row.encryption] : _('Unsupported security')].join(' · '))
					]),
					supported ? button(_('Add'), () => add({ ...row, band: band.value })) : null
				], 'wisp-row');
			});
			filter.hidden = rows.length <= 5;
			filter.oninput = () => {
				const query = filter.value.toLowerCase();
				const matches = items.filter((item, i) =>
					!query || rows[i].ssid.toLowerCase().includes(query) || rows[i].bssid.toLowerCase().includes(query));
				output.replaceChildren(...matches);
				output.scrollTop = 0;
				message.textContent = matches.length ? '' : _('No matching network found.');
			};
			filter.oninput();
		});
	}
	band.addEventListener('change', search);
	search();
}

function connection(data, unverified) {
	const wireless = data.uplink === 'wireless';
	const info = [];
	if (wireless && data.links?.length) {
		for (const link of data.links)
			info.push(link.bssid + ' / ' + link.frequency + ' MHz');
	}
	else if (wireless) {
		if (data.bssid) info.push(data.bssid);
		if (data.frequency) info.push(data.frequency + ' MHz');
	}
	if (data.ipv4) info.push(data.ipv4);
	if (data.ipv6) info.push(data.ipv6);
	if (data.vpn) info.push(_('VPN active'));
	const state = data.state;
	return E('div', { 'aria-live': 'polite' }, [
		group([
			E('strong', { 'class': 'wisp-state', 'data-state': state }, [states[state] || _('Unknown')]),
			wireless ? ssid(data.ssid) : data.uplink === 'wired' && state !== 'wired' ? _('Wired') : null,
			wireless ? signal(data.signal) : null
		]),
		unverified ? E('strong', { 'class': 'wisp-warning' }, [verificationOff]) : null,
		info.length ? note(info.join(' · ')) : null,
		data.message ? note(data.message === 'not_found' ? _('No matching network found.') : problem(data.message)) : null,
		data.portal || state === 'portal' || state === 'limited' ? E('div', { 'class': 'wisp-portal' }, [
			E('a', {
				href: 'http://detectportal.firefox.com/success.txt',
				target: '_blank', rel: 'noopener noreferrer'
			}, [_('Open the sign-in page')]),
			note(_('Open this link on a device connected to this router and sign in to the upstream network.'))
		]) : null
	]);
}

function confirmNetwork(action, network, apply) {
	const reset = action === 'reset', managed = network.source === 'managed';
	const label = reset ? _('Restore defaults') : managed ? _('Disable') : _('Forget');
	const alert = errorBox();
	ui.showModal(label, [
		ssid(network.ssid),
		note(reset ? _('Discard local changes and use the managed settings again?') :
			managed && network.overridden ? _('Disable this network and discard its local changes and credentials? Restoring it will use the latest managed settings.') :
			managed ? _('Stop using this managed network? You can restore it later.') :
			_('Remove this network and its saved credentials from this router?')),
		alert,
		group([cancel(), button(label, () => apply(action, network.id, {}, alert), reset ? 'apply' : 'remove')], 'right')
	], 'wisp-modal');
}

function savedNetwork(n, data, writable, canConnect, apply) {
	const managed = n.source === 'managed';
	const labels = [managed ? _('Managed') : _('Local')];
	if (n.disabled) labels.push(_('Disabled'));
	else if (n.overridden) labels.push(_('Modified'));
	if (!n.auto_connect) labels.push(_('Manual only'));
	if (n.hidden) labels.push(_('Hidden SSID'));
	if (n.id === data.current) labels.push(_('In use'));
	if (n.id === data.selected) labels.push(_('Selected'));
	const info = [security[n.encryption], n.bands.map(b => bands[b]).join(' / ')];
	if (n.eap) {
		info.push('EAP-' + n.eap.eap_type.toUpperCase());
		if (n.eap.verify_server === false) labels.push(verificationOff);
		else info.push(n.eap.domain_match);
	}
	if (n.mlo) info.push('MLO');
	if (n.bssid) info.push(n.bssid);
	info.push(_('Priority') + ' ' + n.priority);
	return group([
		E('div', { 'class': 'wisp-description' }, [
			group([ssid(n.ssid), E('span', { 'class': 'wisp-source' }, [labels.join(' · ')])]),
			note(info.join(' · '))
		]),
		writable ? group([
			canConnect && !n.disabled && n.id !== data.selected ?
				button(_('Connect'), () => apply('connect', n.id), 'action') : null,
			!n.disabled ? button(_('Edit'), () => editor(n, null, canConnect, apply, data.can_reveal === true)) : null,
			managed && (n.overridden || n.disabled) ?
				button(_('Restore defaults'), () => confirmNetwork('reset', n, apply)) : null,
			!n.disabled ? button(managed ? _('Disable') : _('Forget'),
				() => confirmNetwork('remove', n, apply), 'remove') : null
		]) : null
	], 'wisp-row');
}

function policy(data, canConnect, apply, chosen) {
	const manual = data.paused || data.selected;
	const resumeLabel = data.paused ? _('Resume wireless connections') : data.mode === 'auto' ?
		_('Resume automatic selection') : _('Resume configured mode');
	return [
		group(Object.keys(modes).map(mode => {
			const item = button(modes[mode], () => apply('mode', '', { mode }),
				mode === data.mode ? 'action' : '');
			item.setAttribute('aria-pressed', mode === data.mode);
			item.disabled = !canConnect || mode === data.mode;
			return item;
		}), 'wisp-modes'),
		chosen ? group([_('Preferred network'), ssid(chosen.ssid)], 'wisp-preference') : null,
		note(!canConnect ? _('Wireless uplink is disabled by the managed configuration.') :
			data.paused ? _('Wireless connections are paused until you resume or pick a network.') :
			data.selected ? _('This selection survives restarts. Resume or switch modes to clear it.') :
			data.mode === 'auto' ? _('Prefer wired access. Use saved Wi-Fi networks when the wired uplink is unavailable.') :
			data.mode === 'wired' ? _('Choose Automatic or Prefer wireless to enable automatic Wi-Fi connections.') :
			_('Try saved Wi-Fi networks first. Use Ethernet if Wi-Fi is unavailable.')),
		group([
			canConnect && manual ? button(resumeLabel, () => apply('resume'), 'apply') : null,
			canConnect && !data.paused && (data.selected || data.uplink === 'wireless' || data.state === 'connecting') ?
				button(_('Disconnect'), () => apply('disconnect')) : null,
			data.mode_overridden ?
				button(_('Restore mode') + ' · ' + modes[data.default_mode], () => apply('mode', '', { mode: 'default' })) : null
		])
	];
}

return view.extend({
	load() {
		return status().catch(() => null);
	},

	render(initial) {
		const writable = L.hasViewPermission();
		const failure = errorBox(), notice = errorBox();
		const summary = E('div'), controls = E('div');
		const current = E('div', { 'class': 'cbi-section' }, [summary, controls]);
		const saved = E('div', { 'class': 'cbi-section' });
		const page = E('div', { id: 'wisp', 'class': 'cbi-map' }, [
			E('link', { rel: 'stylesheet', href: L.resource('view/network/wisp.css') }),
			E('h2', {}, [_('Wireless uplink')]),
			failure, notice, current, saved
		]);
		let revision = 0, busy = false, last, lastPolicy, lastStatus;

		function draw(data) {
			if (!data?.ok || !Array.isArray(data.networks)) {
				failure.textContent = problem(data?.error || 'rpc_error');
				current.hidden = saved.hidden = !last;
				return;
			}
			failure.textContent = '';
			current.hidden = saved.hidden = false;
			const canConnect = !data.managed || data.enabled;
			// Keep keyboard focus and avoid repeated announcements on each poll.
			const { networks, ...state } = data;
			const unverified = data.uplink === 'wireless' &&
				networks.find(n => n.id === data.current)?.eap?.verify_server === false;
			const statusKey = JSON.stringify([state, unverified]);
			if (statusKey !== lastStatus) {
				summary.replaceChildren(connection(data, unverified));
				lastStatus = statusKey;
			}
			const chosen = networks.find(n => n.id === data.selected);
			const policyKey = JSON.stringify([canConnect, data.mode, data.mode_overridden, data.default_mode,
				data.selected, chosen?.ssid, data.paused, data.uplink, data.state]);
			if (policyKey !== lastPolicy) {
				const items = writable ? policy(data, canConnect, apply, chosen) : [note(modes[data.mode])];
				controls.replaceChildren(...items.filter(Boolean));
				lastPolicy = policyKey;
			}
			const signature = JSON.stringify([canConnect, data.can_reveal, data.current, data.selected, networks]);
			if (signature === last) return;
			last = signature;
			saved.replaceChildren(
				group([
					E('h3', {}, [_('Saved networks')]),
					writable ? group([
						button(_('Add network'), () => editor(null, null, canConnect, apply)),
						button(_('Scan'), () => scanner(found => editor(null, found, canConnect, apply)), 'action')
					]) : null
				], 'wisp-header'),
				...(data.networks.length ? data.networks.map(n => savedNetwork(n, data, writable, canConnect, apply))
					: [note(_('No saved networks. Scan for a nearby network or enter its name manually.'))])
			);
		}

		async function refresh() {
			const token = ++revision;
			const data = await status().catch(() => null);
			if (token === revision) draw(data);
		}

		async function apply(action, id = '', data = {}, alert = null, connect = false) {
			if (!writable || busy) return;
			busy = true;
			++revision;
			notice.textContent = '';
			if (alert) alert.textContent = '';
			try {
				await locked(alert ? alert.parentNode : page, async () => {
					const result = await change(action, id, data).catch(() => null);
					if (!result?.ok) {
						(alert || notice).textContent = problem(result?.error || 'rpc_error');
						return;
					}
					if (alert) closeModal();
					if (connect) {
						const chosen = result.id && await change('connect', result.id, {}).catch(() => null);
						if (!chosen?.ok)
							notice.textContent = _('Network saved. Could not connect.') + ' ' + problem(chosen?.error || 'rpc_error');
					}
					await refresh();
				});
			}
			finally {
				busy = false;
			}
		}

		draw(initial);
		poll.add(() => busy ? Promise.resolve() : refresh(), 5);
		return page;
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
