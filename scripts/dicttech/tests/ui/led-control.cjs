// SPDX-License-Identifier: GPL-2.0-only
// Run with node led-control.cjs ROOTFS. All browser requests stay in the fixture.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = path.resolve(process.argv[2], 'www');

function fixture(theme, readonly) {
  const styles = theme === 'glass' ? ['glass/css/cascade'] : ['maofan/bootstrap', 'maofan/cascade', 'maofan/mobile'];
  return `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
    ${styles.map(file => '<link rel="stylesheet" href="/luci-static/' + file + '.css">').join('')}
    <script src="/luci-static/resources/cbi.js"></script>
    <script src="/luci-static/resources/luci.js"></script></head><body>
    <div id="maincontent"><div id="view"></div></div><div id="modal_overlay"></div>
    <script>
      window.L = new LuCI({
        scriptname: '/cgi-bin/luci', ubuspath: '/ubus/', resource: '/luci-static/resources',
        media: '/luci-static/${theme}', requestpath: ['admin', 'system', 'leds'],
        nodespec: {satisfied: true, readonly: ${readonly}}, sessionid: '0'.repeat(32), pollinterval: 0
      });
      L.require('view.system.leds').then(view => window.ledView = view);
    </script></body></html>`;
}

async function test(browser, theme, mobile) {
  const viewport = mobile ? { width: 375, height: 770 } : { width: 1260, height: 850 };
  const page = await browser.newPage({ viewport, serviceWorkers: 'block' });
  const writes = [], commands = [], errors = [];
  const name = mobile ? 'cfg01ac11' : 'system';
  const sections = { [name]: { '.index': 0, '.type': 'system', '.name': name, '.anonymous': mobile } };
  if (!mobile) {
    sections.first = { '.index': -1, '.type': 'system', '.name': 'first' };
    sections.status = { '.index': 1, '.type': 'led', '.name': 'status', name: 'LAN',
      sysfs: 'green:lan-3', trigger: 'netdev', dev: 'lan3', mode: 'link tx rx', interval: '50' };
  }
  const plugins = ['none', 'netdev', 'timer', 'default-on', 'heartbeat'];
  let readonly = false, failCommand = false;

  function reply(msg) {
    const [, obj, op, args] = msg.params || [];
    let data = {};
    if (obj === 'luci' && op === 'getLEDs')
      data = { 'green:status': { triggers: plugins }, 'green:lan-3': { triggers: plugins } };
    if (obj === 'file' && op === 'list')
      data.entries = args.path.includes('led-trigger') ? plugins.map(p => ({ name: p + '.js', type: 'file' })) : [];
    if (obj === 'file' && op === 'exec') {
      commands.push([args.command, args.params]);
      data.code = failCommand ? 1 : 0;
    }
    if (obj === 'session') data.access = !readonly;
    if (obj === 'uci' && op === 'get') data.values = args.config === 'system' ? sections : {};
    if (obj === 'uci' && op === 'changes') data.changes = {};
    if (obj === 'uci' && !['get', 'changes'].includes(op)) {
      writes.push([op, args]);
      if (op === 'set') Object.assign(sections[args.section], args.values);
      if (op === 'delete') for (const key of args.options || []) delete sections[args.section][key];
    }
    return { jsonrpc: '2.0', id: msg.id, result: [0, data] };
  }

  await page.route('**/*', async route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin !== 'http://router.invalid') return route.abort();
    if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: fixture(theme, readonly) });
    if (req.method() === 'POST') {
      const msg = req.postDataJSON();
      return route.fulfill({ json: Array.isArray(msg) ? msg.map(reply) : reply(msg) });
    }
    const file = path.join(root, url.pathname);
    if (url.pathname.startsWith('/luci-static/') && fs.existsSync(file) && fs.statSync(file).isFile())
      return route.fulfill({ path: file });
    return route.fulfill({ status: 404, body: 'missing' });
  });
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  const field = key => page.locator('[id="widget.cbid.system.' + name + '.' + key + '"]');
  const mode = field('leds_off'), start = field('leds_start'), end = field('leds_end');
  const boxes = page.locator('#view input[type="checkbox"]');
  const status = boxes.nth(0), ports = boxes.nth(1);
  const off = page.getByRole('button', { name: 'Turn off now' });
  const restore = page.getByRole('button', { name: 'Restore now' });
  const save = () => page.evaluate(() => ledView.handleSave());
  async function press(button, args) {
    const call = page.waitForResponse(r => r.request().method() === 'POST' &&
      r.request().postData().includes('"exec"'));
    await button.click();
    await call;
    assert.deepEqual(commands.at(-1), ['/etc/init.d/led', args]);
  }
  try {
    await page.goto('http://router.invalid/');
    assert.equal(await mode.inputValue(), '0');
    assert.equal(await start.isVisible(), false);
    assert.equal(await end.isVisible(), false);
    assert.equal(await status.isChecked(), true);
    assert.equal(await ports.isChecked(), true);
    await save();
    assert.deepEqual(writes, []);

    await press(off, ['turnoff', 'all']);
    await ports.uncheck();
    await press(off, ['turnoff', 'status']);
    await status.uncheck();
    await off.click();
    await page.locator('.alert-message.warning').filter({ hasText: 'Select at least one LED group.' }).waitFor();
    assert.equal(commands.length, 2);
    await assert.rejects(save, /Select at least one LED group/);
    await page.locator('#modal_overlay button').last().click();
    await ports.check();
    await press(off, ['turnoff', 'ports']);
    await press(restore, ['turnon']);
    assert.deepEqual(writes, []);

    await mode.selectOption('schedule');
    await start.waitFor();
    assert.equal(await start.inputValue(), '22:00');
    assert.equal(await end.inputValue(), '08:00');
    await start.fill('24:30');
    await start.blur();
    await assert.rejects(save, /00:00 to 23:59/);
    await page.locator('#modal_overlay button').last().click();
    await start.fill('08:00');
    await assert.rejects(save, /two times must be different/);
    await page.locator('#modal_overlay button').last().click();
    await start.fill('23:15');
    await end.fill('07:45');
    await end.blur();
    await save();
    assert.deepEqual(writes, [['set', { config: 'system', section: name,
      values: { leds_off: 'schedule', leds_status: '0', leds_start: '23:15', leds_end: '07:45' } }]]);
    await page.reload();
    assert.equal(await mode.inputValue(), 'schedule');
    assert.equal(await status.isChecked(), false);
    assert.equal(await start.inputValue(), '23:15');
    assert.equal(await end.inputValue(), '07:45');
    await status.check();
    await mode.selectOption('1');
    assert.equal(await start.isVisible(), false);
    await save();
    assert.equal(sections[name].leds_off, '1');
    assert.equal(sections[name].leds_start, '23:15');
    assert.equal(sections[name].leds_status, undefined);
    await page.reload();
    assert.equal(await mode.inputValue(), '1');
    await mode.selectOption('0');
    await save();
    assert.equal(sections[name].leds_off, undefined);
    assert.equal(sections[name].leds_end, '07:45');
    failCommand = true;
    await press(off, ['turnoff', 'all']);
    await page.locator('.alert-message.error').filter({ hasText: 'Could not apply the LED change.' }).waitFor();
    assert.ok(writes.every(([, args]) => args.section === name && args.config === 'system'));
    readonly = true;
    await page.reload();
    for (const input of [mode, status, ports, off, restore])
      assert.equal(await input.isDisabled(), true);
    assert.equal(commands.length, 5);
    assert.deepEqual(errors, []);
    console.log(theme, name, 'PASS');
  } finally {
    await page.close();
  }
}

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE, headless: true });
  try {
    for (const theme of ['maofan', 'glass'])
      for (const mobile of [true, false])
        await test(browser, theme, mobile);
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
