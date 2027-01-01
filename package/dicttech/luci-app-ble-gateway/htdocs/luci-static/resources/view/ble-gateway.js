'use strict';
'require view';
'require form';
'require rpc';
'require uci';
'require ui';
'require poll';
'require dom';

const config = 'ble_gateway';
const status = rpc.declare({ object: 'ble-gateway', method: 'status', expect: { '': {} } });
const scan = rpc.declare({ object: 'ble-gateway', method: 'scan', expect: { '': {} } });
const labels = {
	online: _('Online'), offline: _('Offline'), waiting: _('Waiting'), retrying: _('Retrying')
};

function table(headers, rows) {
	return E('div', { 'style': 'overflow-x:auto' }, [ E('table', { 'class': 'table' }, [
		E('tr', { 'class': 'tr table-titles' }, headers.map(h => E('th', { 'class': 'th' }, [ h ]))),
		...rows.map(cells => E('tr', { 'class': 'tr' },
			cells.map(c => E('td', { 'class': 'td' }, [ c ]))))
	]) ]);
}

function readings(s) {
	const rows = (s.devices || []).map(d => {
		const v = d.last_sample;
		const result = (labels[d.status] || d.status) + (d.error ? ' (' + d.error + ')' : '');
		const fields = (s.drivers[d.driver] || {}).fields || [];
		const values = fields.filter(f => d.readings ? d.readings[f.key] && !d.readings[f.key].expired : v && v[f.key] != null).map(f => {
			const r = d.readings && d.readings[f.key];
			const raw = r ? r.value : v[f.key];
			const value = f.key === 'temperature' ? raw.toFixed(2) : raw;
			return E('div', {}, [ _(f.label), ' ', value, ' ', f.unit,
				r ? ' (' + r.age + ' s)' : '' ]);
		});
		if (d.reports != null)
			values.push(E('div', {}, [ _('Frames received / accepted'), ' ', d.reports, ' / ', d.accepted ]));
		return [ d.name, d.model || d.driver, d.id, result, v ? new Date(v.timestamp * 1000).toLocaleString() : '—',
			values.length ? E('div', {}, values) : '—', d.mqtt || '—' ];
	});
	return table([ _('Name'), _('Model'), _('ID'), _('Status'), _('Last success'), _('Measurements'), 'MQTT' ], rows);
}

function addDevice(m, device) {
	return m.save(() => {
		const exists = uci.sections(config, 'device').some(s =>
			(s.address || '').toUpperCase() === device.address && (s.address_type || 'public') === device.address_type);
		if (exists)
			return;
		const sid = uci.add(config, 'device');
		for (const k of [ 'address', 'address_type', 'driver' ])
			uci.set(config, sid, k, device[k]);
		if (device.driver === 'bthome')
			uci.set(config, sid, 'bindkey_file', device.encrypted ? '1' : '0');
		uci.set(config, sid, 'interval', '300');
		uci.set(config, sid, 'enabled', '1');
	});
}

function panel(m, s, busy) {
	const nodes = [ E('h3', {}, [ _('Last readings') ]) ];
	if (s.running)
		nodes.push(readings(s));
	else
		nodes.push(E('p', {}, [ _('Collection is stopped.') ]));
	nodes.push(E('h3', {}, [ _('Nearby sensors') ]));
	if (s.scan) {
		if (s.scan.result !== 'done')
			nodes.push(E('p', {}, [ _('Scan failed'), ' (', s.scan.result, ')' ]));
		else {
			const found = Object.values(s.scan.found || {});
			nodes.push(found.length ? table([ _('Driver'), _('Address'), _('Address type'), 'RSSI', '' ],
				found.map(d => [ (d.model ? d.model + ' · ' : '') + d.driver + (d.encrypted ? ' (' + _('Encrypted') + ')' : ''), d.address, d.address_type, d.rssi + ' dBm',
					E('button', { 'class': 'btn', 'type': 'button', 'disabled': m.readonly || null,
						'click': ui.createHandlerFn(null, () => addDevice(m, d)) }, [ _('Add') ]) ]))
				: E('p', {}, [ _('No supported devices found.') ]));
		}
	}
	if (busy)
		nodes.push(E('p', {}, [ _('Scanning…') ]));
	return nodes;
}

return view.extend({
	load() {
		return Promise.all([ uci.load(config), status() ]);
	},

	render(data) {
		const m = new form.Map(config, _('BLE Gateway'),
			_('Broadcast sensors use passive scanning. Only active GATT initiates connections.'));
		const s = m.section(form.NamedSection, 'main', 'gateway', _('Collection'));
		function flag(section, key, title, initial) {
			const o = section.option(form.Flag, key, title);
			o.default = initial;
			o.rmempty = false;
			return o;
		}
		flag(s, 'enabled', _('Enable collection'), '0');
		const broker = s.option(form.Value, 'host', _('MQTT broker'), _('Leave empty for local readings only.'));
		broker.datatype = 'host';
		let o = s.option(form.Value, 'port', _('Port'));
		o.datatype = 'port';
		o.placeholder = _('8883 with TLS, otherwise 1883');
		const tls = flag(s, 'tls', _('Verify broker with TLS'), '1');
		const ca = flag(s, 'ca_file', _('Use dedicated MQTT CA'), '0');
		ca.description = _('Trust only /etc/ble-gateway.ca.crt instead of the system CA bundle.');
		ca.validate = sid => ca.formvalue(sid) !== '1' || (tls.formvalue(sid) === '1' && !!broker.formvalue(sid)) ||
			_('A dedicated CA requires TLS and a broker.');
		s.option(form.Value, 'username', _('Username'));
		o = flag(s, 'password_file', _('Use password file'), '0');
		o.description = _('Read /etc/ble-gateway.password (root, mode 0600). Requires a username.');
		function topic(key, title, initial) {
			const opt = s.option(form.Value, key, title);
			opt.default = initial;
			opt.rmempty = false;
			opt.validate = (sid, v) => /^[a-zA-Z0-9_.-]+(\/[a-zA-Z0-9_.-]+)*$/.test(v) && v.length <= 96 || _('Invalid topic prefix.');
			return opt;
		}
		topic('topic', _('MQTT topic prefix'), 'ble');
		flag(s, 'discovery', _('Home Assistant discovery'), '0');
		topic('discovery_prefix', _('Discovery prefix'), 'homeassistant').depends('discovery', '1');

		const devices = m.section(form.TypedSection, 'device', _('Sensors'));
		devices.anonymous = true;
		devices.addremove = true;
		flag(devices, 'enabled', _('Enabled'), '1');
		o = devices.option(form.Value, 'name', _('Name'));
		o.datatype = 'maxlength(64)';
		o = devices.option(form.ListValue, 'driver', _('Driver'));
		for (const [ id, driver ] of Object.entries(data[1].drivers))
			o.value(id, driver.model + ' · ' + (driver.passive ? _('Passive') : _('Active GATT')));
		o.default = Object.keys(data[1].drivers)[0];
		o.rmempty = false;
		o = flag(devices, 'bindkey_file', _('Require encrypted BTHome'), '0');
		o.depends('driver', 'bthome');
		o = devices.option(form.DummyValue, '_key', _('BindKey file'));
		o.depends('driver', 'mibeacon');
		o.depends({ driver: 'bthome', bindkey_file: '1' });
		o.description = _('Provision one 32-digit hexadecimal key as root, mode 0600. Restart after rotation. No automatic GATT fallback.');
		o.cfgvalue = sid => {
			const mac = (uci.get(config, sid, 'address') || '').replace(/:/g, '').toLowerCase();
			const suffix = uci.get(config, sid, 'address_type') === 'random' ? 'r' : 'p';
			return /^[0-9a-f]{12}$/.test(mac) ? '/etc/ble-gateway.' + mac + '_' + suffix + '.key' : '—';
		};
		const address = devices.option(form.Value, 'address', _('Address'));
		address.rmempty = false;
		const kind = devices.option(form.ListValue, 'address_type', _('Address type'));
		kind.value('public', _('Public'));
		kind.value('random', _('Random'));
		kind.default = 'public';
		kind.rmempty = false;
		address.validate = (sid, v) => {
			if (!/^([0-9a-f]{2}:){5}[0-9a-f]{2}$/i.test(v))
				return _('Invalid BLE address.');
			return !devices.cfgsections().some(id => id !== sid &&
				(address.formvalue(id) || '').toUpperCase() === v.toUpperCase() &&
				kind.formvalue(id) === kind.formvalue(sid)) || _('Duplicate sensor.');
		};
		o = devices.option(form.Value, 'interval', _('Expected interval (seconds)'),
			_('Passive sensors expire after three intervals. Active GATT waits one interval between connections.'));
		o.datatype = 'range(60,86400)';
		o.default = '300';
		o.rmempty = false;

		// Add/remove also calls m.save(). Check cross-section constraints only
		// for the final Save or Save & Apply, using the parsed UCI flag values.
		this.handleSave = () => m.save(() => {
			const main = uci.get(config, 'main');
			const entries = uci.sections(config, 'device');
			if (main.enabled === '1' && !entries.some(d => d.enabled !== '0'))
				throw new Error(_('Add and enable at least one device.'));
			if (entries.length > 32)
				throw new Error(_('At most 32 sensors are supported.'));
			if (main.password_file === '1' && !main.username)
				throw new Error(_('Username required.'));
			if ((main.discovery === '1' || main.username || main.port) && !main.host)
				throw new Error(_('MQTT broker required.'));
		});

		return m.render().then(formNode => {
			let until = 0, latest = data[1];
			const info = E('div', {}, panel(m, data[1], false));
			const button = E('button', { 'type': 'button', 'class': 'btn cbi-button-action',
				'disabled': m.readonly || null,
				'click': () => scan().then(reply => {
					if (reply.result !== 'started')
						return ui.addNotification(null, E('p', {}, [ _('Radio busy or unavailable. Try again shortly.') ]));
					until = Date.now() + 22000;
					button.disabled = true;
					dom.content(info, panel(m, Object.assign({}, latest, { scan: null }), true));
				}).catch(err => ui.addNotification(null, E('p', {}, [ err.message ]))) }, [ _('Scan for sensors') ]);
			poll.add(() => status().then(state => {
				latest = state;
				if (state.scan || Date.now() > until)
					until = 0;
				button.disabled = m.readonly || !!until;
				dom.content(info, panel(m, state, !!until));
			}), 3);
			return E('div', {}, [ info, button, formNode ]);
		});
	}
});
