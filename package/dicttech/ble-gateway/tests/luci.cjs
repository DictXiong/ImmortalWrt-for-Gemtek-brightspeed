// SPDX-License-Identifier: GPL-2.0-only
// Exercise the actual LuCI classes with local, in-memory RPC fixtures.
const fs = require('node:fs'),
  assert = require('node:assert/strict'),
  path = require('path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = process.argv[2] || process.env.LUCI_BASE;
const view =
  process.argv[3] ||
  path.resolve(__dirname, '../../luci-app-ble-gateway/htdocs/luci-static/resources/view/ble-gateway.js');
const main = {
  '.name': 'main',
  '.index': 0,
  '.type': 'gateway',
  '.anonymous': false,
  enabled: '0',
  topic: 'ble',
  tls: '1',
  ca_file: '0',
  password_file: '0',
  discovery: '0',
  discovery_prefix: 'homeassistant',
};
const values = { main },
  methods = [];
const state = {
  running: false,
  drivers: {
    bthome: { model: 'BTHome v2', passive: true, fields: [] },
    mibeacon: { model: 'LYWSD03MMC (MiBeacon)', passive: true, fields: [
      { key: 'temperature', label: 'Temperature', unit: '°C' },
      { key: 'battery', label: 'Battery', unit: '%' },
    ] },
    qingping: { model: 'Qingping', passive: true, fields: [
      { key: 'co2', label: 'Carbon dioxide', unit: 'ppm' },
      { key: 'pm25', label: 'PM2.5', unit: 'µg/m³' },
    ] },
    govee: { model: 'Govee', passive: true, fields: [] },
    thermopro: { model: 'ThermoPro', passive: true, fields: [] },
    lywsd03mmc: {
      model: 'LYWSD03MMC',
      manufacturer: 'Xiaomi',
      fields: [
        { key: 'temperature', label: 'Temperature', unit: '°C' },
        { key: 'humidity', label: 'Humidity', unit: '%' },
        { key: 'battery_mv', label: 'Battery voltage', unit: 'mV' },
      ],
    },
  },
};
const found = {
  b: { address: '02:00:00:00:00:CD', address_type: 'random', driver: 'qingping', model: 'CGDN1', encrypted: false, rssi: -53 },
  a: { address: '02:00:00:00:00:AB', address_type: 'public', driver: 'mibeacon', encrypted: true, rssi: -66 },
};
function call(q) {
  const [, obj, method, args] = q.params || [];
  const name = obj + '.' + method;
  let data = {};
  methods.push(name);
  switch (name) {
    case 'uci.get':
      data.values = args.config === 'ble_gateway' ? values : {};
      break;
    case 'uci.set':
      Object.assign(values[args.section], args.values);
      break;
    case 'uci.delete':
      if (args.options) args.options.forEach((k) => delete values[args.section][k]);
      else delete values[args.section];
      break;
    case 'uci.add':
      data.section = args.name || 'cfg' + Object.keys(values).length;
      values[data.section] = {
        '.name': data.section,
        '.type': args.type,
        '.anonymous': !args.name,
        '.index': Object.keys(values).length,
        ...args.values,
      };
      break;
    case 'uci.changes':
      data.changes = {};
      break;
    case 'session.access':
      data.access = true;
      break;
    case 'file.list':
      data.entries = [];
      break;
    case 'ble-gateway.status':
      data = state;
      break;
    case 'ble-gateway.scan':
      data.result = 'started';
      state.scan = { result: 'done', found };
      break;
  }
  return { jsonrpc: '2.0', id: q.id, result: [0, data] };
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE, headless: true });
  const errors = [];
  const page = await browser.newPage({ viewport: { width: 1280, height: 850 } });
  page.setDefaultTimeout(8400);
  page.on('pageerror', (e) => {
    console.error(e.message);
    errors.push(e.message);
  });
  page.on('console', (m) => {
    if (m.type() === 'error') console.error(m.text().slice(0, 280));
  });
  await page.route('**/*', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.host !== 'luci.invalid') return route.abort();
    if (req.method() === 'POST') {
      const q = req.postDataJSON();
      return route.fulfill({ json: Array.isArray(q) ? q.map(call) : call(q) });
    }
    if (url.pathname === '/')
      return route.fulfill({
        contentType: 'text/html',
        body: '<!doctype html><html><head><script src="/luci-static/resources/cbi.js"></script><script src="/luci-static/resources/luci.js"></script></head><body><div id="maincontent"><div id="view"></div></div><script>window.L=new LuCI({resource:"/luci-static/resources",media:"/luci-static/resources",scriptname:"/cgi-bin/luci",ubuspath:"/ubus",pollinterval:3,sessionid:"00000000000000000000000000000000",dispatchpath:["admin","services","ble-gateway"],requestpath:["admin","services","ble-gateway"],documentroot:"/www",token:"fixture",readonly:false});L.require("view.ble-gateway")</script></body></html>',
      });
    const file = url.pathname.endsWith('/view/ble-gateway.js')
      ? view
      : path.join(root, url.pathname.replace('/luci-static/resources/', ''));
    if (!file.endsWith('.js') || !fs.existsSync(file)) return route.fulfill({ status: 404, body: 'missing' });
    return route.fulfill({ path: file, contentType: 'application/javascript' });
  });
  try {
    await page.goto('http://luci.invalid/');
    await page.getByText('Collection is stopped.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Scan for sensors' }).click();
    await page.getByText('02:00:00:00:00:AB').waitFor();
    await page.locator('tr').filter({ hasText: '-66 dBm' }).getByRole('button', { name: 'Add' }).click();
    await page.waitForFunction(() =>
      Array.from(document.querySelectorAll('input')).some((e) => e.value === '02:00:00:00:00:AB'),
    );
    assert.equal(values.cfg1.driver, 'mibeacon');
    await page.getByText('/etc/ble-gateway.0200000000ab_p.key').waitFor();
    assert.equal(values.cfg1._key, undefined);
    assert.equal(values.cfg1.address_type, 'public');
    assert.equal(values.main.enabled, '0');
    await page.locator('tr').filter({ hasText: '-66 dBm' }).getByRole('button', { name: 'Add' }).click();
    await page.waitForTimeout(450);
    assert.equal(Object.keys(values).length, 2);
    await page.locator('tr').filter({ hasText: 'CGDN1 · qingping' }).getByRole('button', { name: 'Add' }).click();
    await page.waitForFunction(() =>
      Array.from(document.querySelectorAll('input')).some((e) => e.value === '02:00:00:00:00:CD'),
    );
    assert.equal(values.cfg2.driver, 'qingping');
    assert.equal(values.cfg2.address_type, 'random');
    assert.equal(values.cfg2.bindkey_file, undefined);
    await page
      .locator(
        '[id="cbid.ble_gateway.main.enabled"] input[type=checkbox],input[id="widget.cbid.ble_gateway.main.enabled"]',
      )
      .first()
      .check();
    await page.locator('input[id="widget.cbid.ble_gateway.main.host"]').fill('mqtt.example.test');
    await page.locator('[id="cbid.ble_gateway.main.ca_file"] input[type=checkbox],input[id="widget.cbid.ble_gateway.main.ca_file"]').first().check();
    await page.getByRole('button', { name: 'Save', exact: true }).click();
    await page.waitForTimeout(600);
    assert.equal(values.main.enabled, '1');
    assert.equal(values.main.ca_file, '1');
    assert.equal(values.main.host, 'mqtt.example.test');
    Object.assign(state, {
      running: true,
      devices: [
        {
          driver: 'qingping', model: 'CGDN1', id: '0200000000cd_r', name: 'Air', status: 'online',
          last_sample: { timestamp: 1780000000, co2: 893, pm25: 9 },
          reports: 1, accepted: 1, mqtt: 'ok',
        },
        {
          driver: 'mibeacon',
          id: '0200000000ab_p',
          name: '<sensor>',
          status: 'online',
          last_sample: { timestamp: 1780000000, battery: 84 },
          reports: 6, accepted: 2,
          readings: { temperature: { value: -3.18, age: 20 }, battery: { value: 84, age: 2 } },
          mqtt: 'ok',
        },
      ],
    });
    await page.getByText('Temperature -3.18 °C').waitFor();
    await page.getByText('Battery 84 % (2 s)').waitFor();
    await page.getByText('CGDN1', { exact: true }).waitFor();
    await page.getByText('Carbon dioxide 893 ppm').waitFor();
    await page.getByText('PM2.5 9 µg/m³').waitFor();
    await page.setViewportSize({ width: 390, height: 850 });
    assert.equal(await page.locator('sensor').count(), 0);
    assert.equal(await page.getByText('<sensor>').count(), 1);
    assert.deepEqual(errors, []);
    console.log(
      'PASS LuCI core, form, UCI and BLE view with mock RPC, scan, dedup, save, display, narrow viewport',
    );
  } catch (e) {
    console.log((await page.locator('body').innerText()).slice(0, 950), methods.slice(-16), values);
    console.log(await page.locator('input').evaluateAll((es) => es.map((e) => e.id).slice(0, 25)));
    throw e;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
