#!/usr/bin/env node
// SPDX-License-Identifier: GPL-2.0-only
'use strict';
// Offline only. LUCI_STATIC_DIR points at a built image's www/luci-static.
// PLAYWRIGHT_MODULE, BROWSER_EXECUTABLE and FRONTEND_SCREENSHOTS are optional.
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const assets = process.env.LUCI_STATIC_DIR;
assert(assets, 'Set LUCI_STATIC_DIR to the built www/luci-static directory');
const root = path.resolve(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, file), 'utf8');
const source = read('luci/www/luci-static/resources/view/network/wisp.js');
const css = read('luci/www/luci-static/resources/view/network/wisp.css');
const menu = JSON.parse(read('luci/usr/share/luci/menu.d/luci-app-wisp.json'))['admin/network/wisp'];
const acl = JSON.parse(read('luci/usr/share/rpcd/acl.d/luci-app-wisp.json'));
assert.deepEqual(acl['luci-app-wisp'].read.ubus.wisp, ['status']);
assert.deepEqual(acl['luci-app-wisp'].write.ubus.wisp, ['scan', 'change']);
assert.deepEqual(acl['luci-app-wisp-secrets'].write.ubus.wisp, ['reveal']);
assert(!acl['luci-app-wisp-secrets'].read);
assert.deepEqual(menu.action, { type: 'view', path: 'network/wisp' });
assert.deepEqual(menu.depends.acl, ['luci-app-wisp']);
assert.deepEqual(menu.depends.uci, { network: { wan: 'interface' } });
const zh = Object.fromEntries(Array.from(read('po/zh_Hans/wisp.po')
	.matchAll(/^msgid "(.+)"\nmsgstr "(.+)"$/gm), match => match.slice(1)));
for (const [,key] of source.matchAll(/_\('([^']+)'\)/g)) assert(zh[key], 'Missing translation: ' + key);
assert.equal(zh[menu.title], '无线上联');

async function setup(browser, { mobile = false, readonly = false, standalone = false, maofan = false } = {}) {
	const page = await browser.newPage({ viewport: mobile ? { width: 360, height: 780 } : { width: 1280, height: 900 } });
	page.setDefaultTimeout(3500);
	const errors = [];
	page.on('pageerror', error => errors.push(error.message));
	await page.route('**/*', route => {
		errors.push('Unexpected request: ' + route.request().url().split('?')[0]);
		return route.abort();
	});
	await page.setContent('<body><div id="content-wrap"><div id="content"><div id="maincontent"><div id="view"></div></div></div></div></body>');
	if (maofan) {
		const style = file => fs.readFileSync(path.join(assets, 'maofan', file), 'utf8');
		await page.addStyleTag({ content: style('cascade.css').replace('@import url("bootstrap.css");', () => style('bootstrap.css')) });
	}
	else {
		await page.addStyleTag({ path: path.join(assets, 'glass/css/cascade.css') });
		if (mobile) await page.addStyleTag({ path: path.join(assets, 'glass/css/dark.css') });
	}
	await page.addScriptTag({ path: path.join(assets, 'resources/luci.js') });
	await page.addScriptTag({ path: path.join(assets, 'resources/cbi.js') });
	await page.evaluate(async ({ source, css, uiSource, readonly, standalone, labels }) => {
		const L = window.L = Object.create(LuCI.prototype);
		const dom = await L.require('dom'), base = await L.require('baseclass');
		const E = dom.create.bind(dom);
		const _ = s => labels[s] || s;
		L.resource = file => {
			if (file !== 'view/network/wisp.css') throw Error('Unknown resource');
			return 'data:text/css,' + encodeURIComponent(css);
		};
		L.hasViewPermission = () => !readonly;
		const UI = new Function('L', 'dom', 'baseclass', 'E', '_', uiSource)(L, dom, base, E, _);
		const ui = new UI();
		const pre = {
			id: 'managed_alpha', source: 'managed', ssid: 'Lobby guest', priority: 200,
			encryption: 'psk2', auto_connect: true, hidden: false, bands: ['2g', '5g'], mlo: false,
			bssid: '', has_key: true, overridden: false, disabled: false
		};
		const local = { ...pre, source: 'local', id: 'local_1', ssid: '<b>Not markup</b>', priority: 50, auto_connect: false };
		window.state = {
			ok: true, managed: !standalone, enabled: !standalone, paused: false,
			mode: standalone ? 'wired' : 'auto', default_mode: standalone ? 'wired' : 'auto', mode_overridden: false,
			state: standalone ? 'disabled' : 'portal', portal: !standalone,
			uplink: standalone ? 'none' : 'wireless', current: standalone ? '' : pre.id,
			selected: '', ssid: pre.ssid, bssid: '02:00:00:00:00:01', signal: -56, frequency: 5180,
			ipv4: '192.0.2.3', ipv6: '2001:db8:1111:2222:3333:4444:5555:6666',
			networks: standalone ? [] : [pre, local], message: '', can_reveal: !readonly
		};
		window.calls = [];
		const rpc = { declare({ object, method, params }) {
			if (object !== 'wisp') throw Error('Unknown object');
			return async (...args) => {
				if (method === 'status') {
					if (window.defer) {
						window.defer = false;
						return new Promise(resolve => { window.release = resolve; });
					}
					if (window.statusError) throw Error('private transport error');
					return structuredClone(state);
				}
				const body = Object.fromEntries(params.map((k, i) => [k, args[i]]));
				calls.push(structuredClone(body));
				if (method === 'reveal') {
					if (window.fail === 'reveal') throw Error('private transport error');
					const result = { ok: true, key: 'fixture-only-' + body.id };
					if (window.holdReveal)
						return new Promise(resolve => { window.finishReveal = () => resolve(result); });
					return result;
				}
				if (method === 'scan') {
					const ap = { ssid: 'Café <img src=x>', channel: 36, encryption: 'sae', bssid: '02:00:00:00:00:02', signal: -42 };
					if (window.enterpriseScan) return { ok: true, results: [{ ...ap, encryption: 'wpa2' }] };
					if (body.band === '2g') {
						const results = Array.from({ length: 512 }, (_, i) => ({
							...ap, channel: 1, signal: -40 - i % 45,
							ssid: i ? 'Hotel-' + i : '<svg onload=window.pwn=1>'.padEnd(32, 'Z'),
							bssid: '02:00:00:00:0' + (i >> 8) + ':' + (i % 256).toString(16).padStart(2, '0')
						}));
						return new Promise(resolve => { window.finishScan = () => resolve({ ok: true, results }); });
					}
					return { ok: true, results: [{ ...ap, encryption: 'unsupported', signal: -75 }, ap] };
				}
				if (method !== 'change') throw Error('Unknown method');
				if (window.fail === body.action) return { ok: false, error: 'busy' };
				if (body.action === 'mode') {
					state.mode_overridden = body.data.mode !== 'default';
					state.mode = state.mode_overridden ? body.data.mode : state.default_mode;
					state.selected = '';
					state.paused = false;
				}
				if (body.action === 'connect') state.selected = body.id;
				if (body.action === 'disconnect') state.paused = true;
				if (body.action === 'resume') { state.selected = ''; state.paused = false; }
				return { ok: true, id: body.id || 'local_2' };
			};
		} };
		const poll = { add(fn) { window.refreshWisp = fn; } };
		const view = { extend: v => v };
		const module = new Function('L', 'E', '_', 'rpc', 'view', 'ui', 'poll', source)(L, E, _, rpc, view, ui, poll);
		document.querySelector('#view').replaceChildren(module.render(await module.load()));
	}, { source, css, uiSource: fs.readFileSync(path.join(assets, 'resources/ui.js'), 'utf8'), readonly, standalone, labels: mobile ? zh : {} });
	await page.waitForFunction(() => getComputedStyle(document.querySelector('.wisp-header')).display === 'flex');
	const shot = async name => {
		// Glass transitions #content-wrap from its desktop sidebar offset to zero.
		// Measure the actual layout once CSS animations have finished.
		await page.evaluate(() => Promise.allSettled(document.getAnimations()
			.filter(a => Number.isFinite(a.effect.getTiming().iterations)).map(a => a.finished)));
		const overflow = await page.evaluate(() =>
			[document.documentElement, ...document.querySelectorAll('#wisp, #wisp .cbi-section, .wisp-modal, .wisp-row')]
				.filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.className));
		assert.deepEqual(overflow, [], 'Unexpected horizontal scrolling');
		if (process.env.FRONTEND_SCREENSHOTS)
			await page.screenshot({ path: path.join(process.env.FRONTEND_SCREENSHOTS, (maofan ? 'maofan-' : '') + name + '.png'), fullPage: true, animations: 'disabled' });
	};
	const close = async () => { await page.close(); assert.deepEqual(errors, []); };
	return { page, shot, close };
}

function click(container, name) {
	return container.getByRole('button', { name, exact: true }).click();
}
const lastCall = page => page.evaluate(() => calls.at(-1));

async function desktop(browser) {
	const { page, shot, close } = await setup(browser);
	const managed = page.locator('.wisp-row').first(), local = page.locator('.wisp-row').last();
	const modal = page.getByRole('dialog');
	await shot('desktop');
	assert.equal(await local.locator('b').count(), 0);
	assert.equal(await local.locator('.wisp-ssid').textContent(), '<b>Not markup</b>');
	assert.equal(await page.getByRole('link').getAttribute('href'), 'http://detectportal.firefox.com/success.txt');
	assert.equal(await page.getByRole('link').getAttribute('rel'), 'noopener noreferrer');
	assert.match(await page.locator('#wisp').textContent(), /-56 dBm/);
	for (const status of ['limited', 'online', 'portal']) {
		await page.evaluate(async value => {
			Object.assign(state, { state: value, portal: value === 'portal' });
			await refreshWisp();
		}, status);
		assert.equal(await page.getByRole('link').count(), status === 'online' ? 0 : 1);
	}

	// A poll started before a change must not roll back the new mode.
	await page.evaluate(() => { window.defer = true; window.stale = refreshWisp(); });
	await click(page, 'Prefer wireless');
	assert.deepEqual(await lastCall(page), { action: 'mode', id: '', data: { mode: 'wireless' } });
	await page.evaluate(async () => { release({ ...state, mode: 'wired' }); await stale; });
	assert.equal(await page.locator('[aria-pressed=true]').textContent(), 'Prefer wireless');
	await click(page, 'Wired only');
	await click(page, 'Restore mode · Automatic');
	assert.equal((await lastCall(page)).data.mode, 'default');
	await click(local, 'Connect');
	assert.deepEqual(await lastCall(page), { action: 'connect', id: 'local_1', data: {} });
	assert.match(await page.locator('.wisp-preference').textContent(), /Not markup/);
	for (const width of [320, 768, 1440]) {
		await page.setViewportSize({ width, height: 800 });
		await shot('manual-' + width);
	}
	await click(page, 'Resume automatic selection');
	assert.equal((await lastCall(page)).action, 'resume');
	await click(page, 'Disconnect');
	assert.equal((await lastCall(page)).action, 'disconnect');
	assert.doesNotMatch(await page.locator('#wisp').innerText(), /(^|\n)null(\n|$)/);
	await click(page, 'Resume wireless connections');
	assert.equal((await lastCall(page)).action, 'resume');

	await click(managed, 'Edit');
	const key = modal.locator('input[type=password]');
	assert.equal(await key.inputValue(), '');
	await modal.locator('summary').click();
	await modal.getByRole('spinbutton').fill('1001');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /1000/);
	await modal.getByRole('spinbutton').fill('215');
	await page.evaluate(async () => { state.signal--; await refreshWisp(); });
	await click(modal, 'Save');
	assert.deepEqual(await lastCall(page), { action: 'save', id: 'managed_alpha', data: { priority: 215 } });

	await click(managed, 'Edit');
	await modal.locator('summary').click();
	await modal.getByLabel('Lock to this access point').check();
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /BSSID/);
	await modal.getByLabel('BSSID').fill('ff:ff:ff:ff:ff:ff');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /BSSID/);
	await modal.getByLabel('BSSID').fill('02:00:00:00:00:09');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /password/);
	await key.fill('x'.repeat(16));
	await page.evaluate(() => { window.fail = 'save'; });
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /busy/);
	await page.evaluate(() => { window.fail = ''; });
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { bssid: '02:00:00:00:00:09', key: 'x'.repeat(16) });
	assert.equal(await page.locator('#modal_overlay input[type=password]').inputValue(), '');

	await click(managed, 'Edit');
	await modal.getByRole('combobox').selectOption('none');
	assert.equal(await modal.getByLabel('Connect automatically').isChecked(), false);
	await modal.getByLabel('Connect automatically').check();
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { encryption: 'none', auto_connect: true });

	await click(local, 'Edit');
	await modal.getByLabel('Network name (SSID)').fill('另一个网络');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /password/);
	await key.fill('demo');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /8–63/);
	await page.keyboard.press('Escape');
	assert.equal(await modal.count(), 0);
	assert.equal(await page.locator('#modal_overlay input[type=password]').inputValue(), '');
	await click(managed, 'Disable');
	await click(modal, 'Disable');
	assert.deepEqual(await lastCall(page), { action: 'remove', id: 'managed_alpha', data: {} });
	await page.evaluate(async () => { state.networks[0].disabled = true; await refreshWisp(); });
	assert.equal(await managed.getByRole('button').count(), 1);
	await click(managed, 'Restore defaults');
	await click(modal, 'Restore defaults');
	assert.deepEqual(await lastCall(page), { action: 'reset', id: 'managed_alpha', data: {} });
	await click(local, 'Forget');
	await click(modal, 'Forget');
	assert.deepEqual(await lastCall(page), { action: 'remove', id: 'local_1', data: {} });

	await page.evaluate(async () => { window.statusError = true; await refreshWisp(); });
	assert.match(await page.locator('#wisp').textContent(), /Unable to reach/);
	assert.doesNotMatch(await page.locator('#wisp').textContent(), /private transport/);
	await page.evaluate(async () => {
		window.statusError = false;
		Object.assign(state, { enabled: false, state: 'error', portal: false, message: 'auth_failed' });
		await refreshWisp();
	});
	assert.match(await page.locator('#wisp').textContent(), /802\.1X authentication failed\. Check the EAP method and credentials\./);
	await page.evaluate(async () => { state.message = 'certificate_failed'; await refreshWisp(); });
	const rejected = await page.locator('#wisp').textContent();
	assert.match(rejected, /Server certificate rejected\. Check the server name, trusted CA and router clock\./);
	assert.doesNotMatch(rejected, /802\.1X authentication failed/);
	assert.equal(await page.getByRole('link').count(), 0);
	assert.equal(await page.locator('.wisp-modes button:enabled').count(), 0);
	assert.equal(await page.getByRole('button', { name: 'Connect', exact: true }).count(), 0);
	await close();
}

async function phone(browser, maofan = false) {
	const { page, shot, close } = await setup(browser, { mobile: true, maofan });
	const modal = page.getByRole('dialog');
	await shot('mobile');
	await click(page, '扫描');
	assert.equal((await lastCall(page)).band, '5g');
	await modal.getByRole('combobox').selectOption('2g');
	assert.equal((await lastCall(page)).band, '2g');
	assert.equal(await modal.getByRole('status').textContent(), '正在扫描…');
	assert.equal(await modal.getByRole('combobox').isDisabled(), true);
	assert.equal(await modal.locator('.wisp-row').count(), 0);
	await page.evaluate(() => finishScan());
	const entries = modal.locator('.wisp-row');
	assert.equal(await entries.count(), 512);
	assert.equal(await modal.locator('svg').count(), 0);
	assert.equal(await page.evaluate(() => window.pwn), undefined);
	assert(await modal.locator('.wisp-results').evaluate(e => e.scrollHeight > e.clientHeight));
	await shot('mobile-crowded');
	const filter = modal.getByRole('textbox');
	await filter.fill('zzz');
	assert.equal(await entries.count(), 1);
	assert.equal(await entries.locator('.wisp-ssid').textContent(), '<svg onload=window.pwn=1>'.padEnd(32, 'Z'));
	await filter.fill('01:FF');
	assert.equal(await entries.count(), 1);
	assert.equal(await entries.locator('.wisp-ssid').textContent(), 'Hotel-511');
	await filter.fill('not found');
	assert.equal(await modal.getByRole('status').textContent(), '未找到匹配的网络。');
	assert.equal(await page.evaluate(() => calls.length), 2);
	await modal.getByRole('combobox').selectOption('6g');
	assert.equal((await lastCall(page)).band, '6g');
	assert.equal(await filter.count(), 0);
	await shot('mobile-scan');
	assert.equal(await modal.locator('img').count(), 0);
	assert.equal(await modal.getByRole('button', { name: '添加', exact: true }).count(), 1);
	await click(modal, '添加');
	await shot('mobile-form');
	assert.equal(await modal.getByLabel('网络名称（SSID）').inputValue(), 'Café <img src=x>');
	const password = modal.locator('#wisp-password');
	await password.fill('z'.repeat(12));
	await click(modal, '显示密码');
	assert.equal(await password.getAttribute('type'), 'text');
	await click(modal, '隐藏密码');
	assert.equal(await password.getAttribute('type'), 'password');
	assert.equal(await password.inputValue(), 'z'.repeat(12));
	await modal.locator('summary').click();
	assert.equal(await modal.getByLabel('6 GHz', { exact: true }).isChecked(), true);
	const mlo = modal.getByLabel('多链路操作（MLO）');
	assert.equal(await mlo.isDisabled(), true);
	await modal.getByLabel('5 GHz', { exact: true }).check();
	await mlo.check();
	assert.equal(await modal.getByLabel('BSSID').inputValue(), '02:00:00:00:00:02');
	assert(await modal.getByLabel('BSSID').isDisabled());
	assert(!await modal.getByLabel('锁定此接入点').isChecked());
	await modal.getByLabel('锁定此接入点').check();
	assert(await modal.getByLabel('BSSID').isEnabled());
	await shot('mobile-options');
	await page.evaluate(() => { window.fail = 'connect'; });
	await click(modal, '保存并连接');
	const [save, connect] = await page.evaluate(() => calls.slice(-2));
	assert.deepEqual(save, { action: 'save', id: '', data: {
		ssid: 'Café <img src=x>', encryption: 'sae', priority: 50, bssid: '02:00:00:00:00:02',
		mlo: true, bands: ['5g', '6g'], hidden: false, auto_connect: true, key: 'z'.repeat(12)
	} });
	assert.deepEqual(connect, { action: 'connect', id: 'local_2', data: {} });
	assert.match(await page.locator('#wisp').textContent(), /网络已保存/);
	await click(page.locator('#wisp .wisp-row').first(), '编辑');
	await click(modal, '显示已保存的密码');
	assert.equal(await modal.getByLabel('已保存的密码', { exact: true }).inputValue(), 'fixture-only-managed_alpha');
	await shot('mobile-preview');
	await click(modal, '取消');
	assert.equal(await page.locator('#wisp-saved').inputValue(), '');
	await close();
}

async function passwords(browser, maofan) {
	const { page, shot, close } = await setup(browser, { maofan });
	await page.clock.install();
	const modal = page.getByRole('dialog');
	const managed = page.locator('.wisp-row').first(), local = page.locator('.wisp-row').last();
	const draft = page.locator('#wisp-password'), preview = page.locator('#wisp-saved');
	const show = () => click(modal, 'Show saved password');
	const count = () => page.evaluate(() => calls.length);
	const hidden = async () => {
		assert.equal(await preview.inputValue(), '');
		assert(await preview.isHidden());
	};
	await click(managed, 'Edit');
	await page.evaluate(() => refreshWisp());
	await hidden();
	assert.equal(await count(), 0);
	await show();
	assert.deepEqual(await lastCall(page), {
		id: 'managed_alpha', ssid: 'Lobby guest', encryption: 'psk2', bssid: ''
	});
	assert.equal(await preview.inputValue(), 'fixture-only-managed_alpha');
	assert(!await preview.isEditable() && await draft.isHidden());
	assert.equal(await draft.inputValue(), '');
	await shot('preview');
	await click(modal, 'Hide password');
	await hidden();
	await show();
	await page.clock.fastForward(31000);
	await hidden();
	await show();
	await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
	await hidden();
	await show();
	await modal.locator('summary').click();
	await modal.getByRole('spinbutton').fill('92');
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { priority: 92 });
	await hidden();

	await click(local, 'Edit');
	await show();
	assert.equal(await preview.inputValue(), 'fixture-only-local_1');
	await modal.getByLabel('Network name (SSID)').fill('Other');
	await hidden();
	const previous = await count();
	await draft.fill('new draft');
	await click(modal, 'Show password');
	assert.equal(await draft.getAttribute('type'), 'text');
	assert.equal(await count(), previous, 'draft visibility never fetches a saved key');
	await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
	assert.equal(await draft.getAttribute('type'), 'password');
	assert.equal(await draft.inputValue(), 'new draft');
	await click(modal, 'Show password');
	await page.keyboard.press('Escape');
	await hidden();
	assert.equal(await draft.inputValue(), '');
	assert.equal(await draft.getAttribute('type'), 'password');

	await click(managed, 'Edit');
	await page.evaluate(() => { window.fail = 'reveal'; });
	await show();
	assert.match(await modal.getByRole('alert').textContent(), /Unable to show/);
	assert.doesNotMatch(await modal.innerText(), /private transport/);
	await hidden();
	await page.evaluate(() => { window.fail = ''; window.holdReveal = true; });
	await show();
	await page.evaluate(() => { window.dispatchEvent(new Event('pagehide')); finishReveal(); });
	await hidden();
	await show();
	await draft.fill('replacement');
	await page.evaluate(() => finishReveal());
	await hidden();
	assert.equal(await draft.inputValue(), 'replacement');
	await click(modal, 'Show password');
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { key: 'replacement' });
	assert.equal(await draft.inputValue(), '');

	await click(managed, 'Edit');
	await show();
	await click(modal, 'Cancel');
	await page.evaluate(() => finishReveal());
	await hidden();
	await page.evaluate(async () => {
		window.holdReveal = false;
		state.can_reveal = false;
		await refreshWisp();
	});
	await click(managed, 'Edit');
	assert.equal(await modal.getByRole('button', { name: 'Show saved password' }).count(), 0);
	const before = await count();
	await draft.fill('local entry');
	await click(modal, 'Show password');
	assert.equal(await draft.getAttribute('type'), 'text');
	assert.equal(await count(), before);
	await click(modal, 'Cancel');
	await close();
}

async function accessPointLock(browser) {
	const { page, close } = await setup(browser);
	const modal = page.getByRole('dialog');
	const lock = modal.getByLabel('Lock to this access point');
	const address = modal.getByLabel('BSSID');
	await click(page, 'Scan');
	await click(modal, 'Add');
	assert(await address.isVisible() && await address.isDisabled() && !await lock.isChecked());
	assert.equal(await address.inputValue(), '02:00:00:00:00:02');
	await lock.check();
	await lock.uncheck();
	await modal.getByLabel('Password', { exact: true }).fill('local entry');
	await click(modal, 'Save');
	assert.equal((await lastCall(page)).data.bssid, '');
	await page.evaluate(async () => {
		state.networks[0].bssid = '02:00:00:00:00:02';
		await refreshWisp();
	});
	await click(page.locator('.wisp-row').first(), 'Edit');
	assert(await lock.isChecked() && await address.isEnabled());
	await click(modal, 'Show saved password');
	await lock.uncheck();
	assert.equal(await modal.locator('#wisp-saved').inputValue(), '');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /password/);
	await modal.getByLabel('Password', { exact: true }).fill('new local key');
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { bssid: '', key: 'new local key' });
	await close();
}

async function enterprise(browser) {
	const { page, shot, close } = await setup(browser);
	const modal = page.getByRole('dialog');
	const field = name => modal.getByLabel(name, { exact: true });
	const error = () => modal.getByRole('alert').textContent();
	const pass = modal.locator('input[type=password]');
	await page.evaluate(() => { window.enterpriseScan = true; });
	await click(page, 'Scan');
	await click(modal, 'Add');
	assert.equal(await field('Security').inputValue(), 'wpa2');
	assert.equal(await field('EAP method').inputValue(), 'peap');
	await click(modal, 'Save');
	assert.match(await error(), /identity/);
	await field('Identity').fill('test-user');
	await field('Anonymous identity (optional)').fill('test-outer');
	await field('Authentication server name').fill('*.invalid');
	await click(modal, 'Save');
	assert.match(await error(), /DNS/);
	await field('Authentication server name').fill('auth.example.invalid');
	await click(modal, 'Save');
	assert.match(await error(), /1–253/);
	await pass.fill('short');
	await click(modal, 'Show password');
	assert.equal(await field('Password').inputValue(), 'short');
	await click(modal, 'Hide password');
	await shot('peap');
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data.eap, {
		eap_type: 'peap', auth: 'MSCHAPV2', identity: 'test-user', anonymous_identity: 'test-outer',
		password: 'short', domain_match: 'auth.example.invalid', ca_cert: 'system'
	});
	assert.equal((await lastCall(page)).data.bssid, '');
	assert.equal((await lastCall(page)).data.key, undefined);
	await page.evaluate(async () => {
		state.networks[0] = { ...state.networks[0], has_key: false, encryption: 'wpa3',
			eap: { eap_type: 'ttls', auth: 'PAP', custom_ca: false, domain_match: 'auth.example.invalid' } };
		await refreshWisp();
	});
	const managed = page.locator('.wisp-row').first();
	assert.match(await managed.textContent(), /EAP-TTLS/);
	await click(managed, 'Edit');
	assert(!await pass.isVisible());
	assert.equal(await modal.getByRole('button', { name: 'Show saved password' }).count(), 0);
	assert(!await field('Identity').isVisible());
	await modal.locator('summary').click();
	await modal.getByRole('spinbutton').fill('222');
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { priority: 222 });
	await click(managed, 'Edit');
	await field('Network name (SSID)').fill('new site');
	assert(await field('Identity').isVisible());
	assert(!await field('Replace 802.1X credentials').isVisible());
	await click(modal, 'Save');
	assert.match(await error(), /identity/);
	await click(modal, 'Cancel');
	await click(managed, 'Edit');
	await field('Replace 802.1X credentials').check();
	assert.equal(await field('Inner authentication').inputValue(), 'PAP');
	await field('Inner authentication').selectOption('EAP-MSCHAPV2');
	await field('Identity').fill('test-user');
	await pass.fill('sample password');
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { eap: {
		eap_type: 'ttls', auth: 'EAP-MSCHAPV2', identity: 'test-user',
		password: 'sample password', domain_match: 'auth.example.invalid', ca_cert: 'system'
	} });
	await click(managed, 'Edit');
	await field('Replace 802.1X credentials').check();
	await pass.fill('old password');
	await field('EAP method').selectOption('tls');
	assert.equal(await pass.inputValue(), '');
	await field('Identity').fill('test-user');
	await field('Server trust').selectOption('custom');
	const file = buffer => ({ name: 'sample.pem', mimeType: 'application/octet-stream', buffer });
	await field('CA certificate').setInputFiles(file(Buffer.alloc(12289)));
	await click(modal, 'Save');
	assert.match(await error(), /12 KiB/);
	const der = Buffer.concat([Buffer.from([48, 64]), Buffer.alloc(64, 255)]);
	const ca = file(der);
	await field('CA certificate').setInputFiles(ca);
	await field('Client certificate').setInputFiles(ca);
	await field('Client private key').setInputFiles(ca);
	await field('Private key passphrase (optional)').fill('test passphrase');
	await click(modal, 'Show password');
	assert.equal(await field('Private key passphrase (optional)').getAttribute('type'), 'text');
	await click(modal, 'Hide password');
	await modal.locator('summary').click();
	await field('6 GHz').check();
	await shot('tls');
	await click(modal, 'Save');
	await modal.waitFor({ state: 'hidden' });
	const encoded = der.toString('base64');
	assert.deepEqual((await lastCall(page)).data.eap, { eap_type: 'tls', identity: 'test-user',
		domain_match: 'auth.example.invalid', ca_cert: encoded, client_cert: encoded,
		private_key: encoded, private_key_passwd: 'test passphrase' });
	assert.equal(await page.locator('#modal_overlay input[type=file]').evaluateAll(
		fields => fields.reduce((n, input) => n + input.files.length, 0)), 0);
	await close();

	const phone = await setup(browser, { mobile: true });
	await phone.page.setViewportSize({ width: 320, height: 760 });
	await click(phone.page, '添加网络');
	const form = phone.page.getByRole('dialog');
	await form.getByLabel('加密方式', { exact: true }).selectOption('wpa3');
	await form.getByLabel('服务器信任来源', { exact: true }).selectOption('insecure');
	assert.match(await form.innerText(), /路由器无法核实服务器身份/);
	assert(!await form.getByLabel('认证服务器名称', { exact: true }).isVisible());
	await phone.shot('mobile-peap-skip');
	await form.getByLabel('EAP 方法', { exact: true }).selectOption('tls');
	assert(await form.getByLabel('客户端私钥', { exact: true }).isVisible());
	await form.getByLabel('服务器信任来源', { exact: true }).selectOption('custom');
	await form.getByLabel('客户端私钥', { exact: true }).setInputFiles({ ...ca, name: 'sample'.repeat(20) + '.der' });
	await phone.shot('mobile-tls');
	await phone.page.keyboard.press('Escape');
	assert.equal(await phone.page.locator('#modal_overlay input[type=file]').evaluateAll(
		fields => fields.reduce((n, input) => n + input.files.length, 0)), 0);
	await phone.page.evaluate(async () => {
		Object.assign(state, { state: 'error', portal: false, message: 'certificate_failed' });
		await refreshWisp();
	});
	assert.match(await phone.page.locator('#wisp').textContent(), /服务器证书校验失败/);
	await phone.page.evaluate(async () => { state.message = 'auth_failed'; await refreshWisp(); });
	assert.match(await phone.page.locator('#wisp').textContent(), /802\.1X 认证失败/);
	assert.doesNotMatch(await phone.page.locator('#wisp').textContent(), /服务器证书校验失败/);
	await phone.close();
}

async function serverTrust(browser) {
	const { page, shot, close } = await setup(browser);
	const modal = page.getByRole('dialog');
	const field = name => modal.getByLabel(name, { exact: true });
	const trust = field('Server trust'), server = field('Authentication server name');
	const password = modal.locator('input[type=password]');
	const warning = modal.locator('.wisp-warning');
	await page.evaluate(() => { window.enterpriseScan = true; });
	await click(page, 'Scan');
	await click(modal, 'Add');
	assert.equal(await trust.inputValue(), 'system');
	assert(await server.isVisible() && !await warning.isVisible());
	await field('Identity').fill('test-user');
	await server.fill('stale.example.invalid');
	await trust.selectOption('custom');
	await field('CA certificate').setInputFiles({ name: 'stale.pem', mimeType: 'text/plain', buffer: Buffer.alloc(12300) });
	await trust.selectOption('insecure');
	assert(!await server.isVisible() && !await field('CA certificate').isVisible());
	assert(await warning.isVisible());
	assert.match(await warning.textContent(), /cannot verify the server identity/);
	await password.fill('example');
	await shot('peap-skip');
	await click(modal, 'Save and connect');
	await modal.waitFor({ state: 'hidden' });
	const [save, connect] = await page.evaluate(() => calls.slice(-2));
	assert.equal(connect.action, 'connect');
	assert.deepEqual(save.data.eap, {
		eap_type: 'peap', auth: 'MSCHAPV2', identity: 'test-user', password: 'example', verify_server: false
	});
	await page.evaluate(async () => {
		state.networks[0] = { ...state.networks[0], has_key: false, encryption: 'wpa2',
			eap: { eap_type: 'peap', auth: 'MSCHAPV2', verify_server: false } };
		state.selected = '';
		await refreshWisp();
	});
	const row = page.locator('.wisp-row').first();
	assert.match(await row.textContent(), /Server verification off/);
	assert.equal(await page.locator('#wisp .wisp-warning').textContent(), 'Server verification off');
	await click(row, 'Edit');
	assert.match(await modal.innerText(), /Server verification off/);
	assert(!await field('Identity').isVisible());
	await modal.locator('summary').click();
	await modal.getByRole('spinbutton').fill('77');
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, { priority: 77 });
	await click(row, 'Edit');
	await field('Replace 802.1X credentials').check();
	assert.equal(await trust.inputValue(), 'insecure');
	assert.equal(await field('Identity').inputValue(), '');
	await field('EAP method').selectOption('ttls');
	await field('Inner authentication').selectOption('PAP');
	assert.match(await warning.textContent(), /read your password/);
	await field('Network name (SSID)').fill('new site');
	assert.equal(await trust.inputValue(), 'system');
	assert(await server.isVisible() && !await warning.isVisible());
	await field('Identity').fill('test-user');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /DNS/);
	await click(modal, 'Cancel');
	await page.evaluate(async () => {
		state.networks[0].eap = { eap_type: 'peap', auth: 'MSCHAPV2', domain_match: 'auth.example.invalid' };
		await refreshWisp();
	});
	assert.doesNotMatch(await page.locator('#wisp').textContent(), /Server verification off/);
	await close();
}

async function standalone(browser) {
	const { page, close } = await setup(browser, { standalone: true });
	assert.equal(await page.getByRole('button', { name: 'Automatic', exact: true }).isEnabled(), true);
	await click(page, 'Add network');
	const modal = page.getByRole('dialog');
	const ssid = modal.getByLabel('Network name (SSID)');
	await ssid.fill('超'.repeat(11));
	await modal.getByRole('combobox').selectOption('none');
	await click(modal, 'Save');
	assert.match(await modal.getByRole('alert').textContent(), /1–32 bytes/);
	await ssid.fill(' Open test ');
	await modal.getByLabel('Hidden SSID').check();
	assert.equal(await modal.getByLabel('Connect automatically').isChecked(), false);
	await click(modal, 'Save');
	assert.deepEqual((await lastCall(page)).data, {
		ssid: ' Open test ', encryption: 'none', priority: 50, bssid: '', mlo: false,
		bands: ['5g', '2g'], hidden: true, auto_connect: false
	});
	await close();
}

(async () => {
	const browser = await chromium.launch({
		headless: true, executablePath: process.env.BROWSER_EXECUTABLE, args: ['--no-sandbox']
	});
	try {
		await desktop(browser);
		await phone(browser);
		await passwords(browser, false);
		await accessPointLock(browser);
		if (fs.existsSync(path.join(assets, 'maofan/cascade.css'))) {
			await passwords(browser, true);
			await phone(browser, true);
			console.log('PASS: WISP MaoFan desktop and mobile');
		}
		await standalone(browser);
		await enterprise(browser);
		await serverTrust(browser);
		const { page, close } = await setup(browser, { readonly: true });
		assert.equal(await page.locator('#wisp button').count(), 0);
		assert.equal(await page.locator('.wisp-row').count(), 2);
		await close();
		console.log('PASS: WISP offline LuCI + Glass, desktop, mobile, managed, local, enterprise, standalone, read-only');
	}
	finally {
		await browser.close();
	}
})();
