'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const assert = require('node:assert/strict');
const source = fs.readFileSync(path.join(__dirname, 'candidate/www/luci-static/resources/view/mlo.js'), 'utf8').replace(/\n\s*refreshRuntime\s*=\s*function\(nodes\)\s*\{/, '\nrefreshRuntime=function(nodes){');
const start = source.indexOf('{\n    const widthsByBand =');
const end = source.indexOf('\nrefreshRuntime=function(nodes){', start);
assert(start >= 0 && end > start);
const controls = [];
const radios = [
  { '.name': 'radio0', band: '2g', htmode: 'EHT40' },
  { '.name': 'radio1', band: '5g', htmode: 'HE160' },
  { '.name': 'radio2', band: '6g', htmode: 'EHT320' },
  { '.name': 'unknown-radio', band: '60g' }
];
const context = vm.createContext({
  radios, form: { NamedSection: 'NamedSection', ListValue: 'ListValue' },
  _: value => value, radioLabel: radio => radio['.name'],
  uci: { get: (config, sid, key) => {
    assert.equal(config, 'wireless'); assert.equal(key, 'htmode');
    return radios.find(radio => radio['.name'] === sid).htmode;
  } },
  m: { section(type, sid, kind) {
    assert.equal(type, 'NamedSection'); assert.equal(kind, 'wifi-device');
    return { option(valueType, key) {
      assert.equal(valueType, 'ListValue'); assert.equal(key, 'htmode');
      const option = { sid, key, values: [], value(value, label) { this.values.push([value, label]); } };
      controls.push(option); return option;
    } };
  } }
});
vm.runInContext(source.slice(start, end), context);
assert.equal(controls.length, 3);
assert.deepEqual(controls[0].values.map(row => row[0]), ['EHT20', 'EHT40']);
assert.deepEqual(controls[1].values.map(row => row[0]), ['HE160', 'EHT20', 'EHT40', 'EHT80', 'EHT160']);
assert.deepEqual(controls[2].values.map(row => row[0]), ['EHT20', 'EHT40', 'EHT80', 'EHT160', 'EHT320']);
assert(controls.every(control => control.rmempty === false));

// LuCI E() accepts a flat array. Nested arrays turn nodes into text and
// introduce extra commas between radio names.
const profiles = {
  single: { device: 'radio0', mode: 'ap', ssid: 'Single', encryption: 'sae' },
  multi: { device: ['radio0', 'radio1', 'radio2'], mlo: '1', mode: 'ap', ssid: 'Lab <AP>', encryption: 'psk2' },
  invalid: { device: 'radio0', mlo: '1', mode: 'ap', ssid: 'One radio', encryption: 'psk2' }
};
const helpers = source.slice(source.indexOf('function listValues('), source.indexOf('return view.extend('));
const format = "String.prototype.format = function(...args) { return this.replace(/%s/g, () => args.shift()); };\n";
const overview = vm.runInNewContext(format + helpers + '\nrenderSectionOverview', {
  L: { toArray: value => value == null ? [] : [value].flat() },
  _: text => text,
  uci: { get: (config, sid) => { assert.equal(config, 'wireless'); return profiles[sid]; } },
  E(tag, attrs, children) {
    const list = Array.isArray(children) ? children : [children];
    assert(!list.some(Array.isArray), 'nested LuCI element array in ' + tag);
    return { tag, attrs, text: list.map(child => child?.text ?? String(child)).join('') };
  }
});
const byName = Object.fromEntries(radios.map(radio => [radio['.name'], radio]));
assert.match(overview('single', byName).text, /Single-link/);
const multi = overview('multi', byName).text;
assert(multi.includes('Lab <AP>'));
assert(multi.includes('radio0 | 2g, radio1 | 5g, radio2 | 6g'));
assert(multi.includes('WPA3-SAE or OWE'));
const invalid = overview('invalid', byName).text;
assert(invalid.includes('Needs at least two radios') && invalid.includes('WPA3-SAE or OWE'));
const report = { passed: true, offlineOnly: true, preservedExistingLegacyWidth: true, profileRendering: true,
  onlyWifiDeviceHtmodeTargets: true, controls: controls.map(({ sid, key, values }) => ({ sid, key, values })) };
fs.writeFileSync(path.join(__dirname, 'mlo-form-result.json'), JSON.stringify(report, null, 2) + '\n');
console.log('PASS: radio width controls, HE160 preservation, multi-radio labels and inline warnings');
