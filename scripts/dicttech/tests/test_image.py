#!/usr/bin/env python3
"""Synthetic, public fixtures for the final FIT/partition compatibility gate."""
import copy
import contextlib
import io
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

SOURCE = Path(__file__).resolve().parents[1] / 'check-image.py'
spec = importlib.util.spec_from_file_location('check_ap_image', SOURCE)
check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)


def cell(*values):
    return struct.pack('>' + 'I' * len(values), *values)


def text(value):
    return value.encode() + b'\0'


def tree(nodes):
    names, offsets = bytearray(), {}
    for props in nodes.values():
        for key in props:
            if key not in offsets:
                offsets[key] = len(names); names.extend(text(key))
    paths = set(nodes)
    for path in tuple(paths):
        while path != '/':
            path = path.rsplit('/', 1)[0] or '/'; paths.add(path)
    def encode(path):
        name = '' if path == '/' else path.rsplit('/', 1)[1]
        result = bytearray(cell(1) + text(name))
        result.extend(b'\0' * (-len(result) % 4))
        for key, value in nodes.get(path, {}).items():
            result.extend(cell(3, len(value), offsets[key]) + value)
            result.extend(b'\0' * (-len(result) % 4))
        prefix = path.rstrip('/') + '/'
        for child in sorted(p for p in paths if p.startswith(prefix) and p != path and '/' not in p[len(prefix):]):
            result.extend(encode(child))
        result.extend(cell(2)); return result
    body = encode('/') + cell(9)
    start = 56; strings = start + len(body); total = strings + len(names)
    return cell(0xd00dfeed, total, start, strings, 40, 17, 16, 0, len(names), len(body)) + b'\0' * 16 + body + names


def device(layout='legacy', old_alias=False):
    board = 'gemtek,xr1710g' + ('-ubi' if layout == 'ubi' else '')
    compatible = text(board) + (text('gemtek,xr1710g-ubi') if old_alias else b'') + text('airoha,an7581')
    nodes = {'/': {'compatible': compatible}, '/chosen': {'rootdisk': cell(55)},
             '/soc/nand/partitions': {'compatible': text('fixed-partitions'), '#address-cells': cell(1), '#size-cells': cell(1)}}
    nodes['/soc/i2c0@1fbf8000'] = {'compatible': text('airoha,an7581-i2c'),
                                 'reg': cell(0, 0x1fbf8000, 0, 0x100), 'status': text('okay')}
    nodes['/soc/i2c0@1fbf8000/hwmon@2e'] = {'compatible': text('nuvoton,nct7802'), 'reg': cell(0x2e)}
    if layout == 'legacy':
        nodes['/soc/i2c0@1fbf8000/hwmon@2e/channel@2'] = {'reg': cell(2), 'status': text('disabled')}
    for name, offset, size, ro in check.PARTITIONS[layout]:
        path = '/soc/nand/partitions/' + name + '@' + format(offset, 'x')
        nodes[path] = {'label': text(name), 'reg': cell(offset, size)}
        if ro:
            nodes[path]['read-only'] = b''
        if name == 'ubi':
            ubi = path
    nodes[ubi + '/volumes/fit'] = {'volname': text('fit'), 'phandle': cell(55)}
    factory = ubi + '/volumes/factory'; nodes[factory] = {'volname': text('factory')}
    offsets = [(0, 0x1e00), (0x5000, 6), (0x6000, 6)] if layout == 'legacy' else [(0x5000, 0x1e00), (0x6c, 17), (0x86, 17)]
    for index, (offset, size) in enumerate(offsets):
        nodes[factory + '/nvmem-layout/cell' + str(index)] = {'reg': cell(offset, size), 'phandle': cell(60 + index)}
    nodes['/soc/ethernet@1fb64000'] = {'compatible': text('airoha,an7581-xpon-mac'), 'status': text('disabled')}
    nodes['/soc/pcs@1fa08000'] = {'phandle': cell(65)}
    nodes['/soc/pcs@1fa09000'] = {'phandle': cell(66)}
    nodes['/soc/npu@1e900000'] = {
        'phandle': cell(67),
        'firmware-name': text('airoha/en7581_MT7996_npu_rv32.bin') + text('airoha/en7581_MT7996_npu_data.bin'),
    }
    eth = '/soc/ethernet@1fb50000'
    nodes[eth] = {'airoha,npu': cell(67)}
    for port, mac in ((1, cell(62, 4)), (2, cell(61, 0)), (4, cell(62, 0))):
        props = {'nvmem-cells': mac, 'nvmem-cell-names': text('mac-address')}
        if port != 1:
            props.update({'phy-mode': text('usxgmii'), 'pcs-handle': cell(65 if port == 2 else 66)})
        nodes[f'{eth}/ethernet@{port}'] = props
    return nodes


def metadata(layout='legacy'):
    board = 'gemtek,xr1710g' + ('-ubi' if layout == 'ubi' else '')
    result = {'metadata_version': '1.1', 'compat_version': '1.0' if layout == 'legacy' else '2.0',
              'supported_devices': [board] if layout == 'legacy' else ['requires layout compatibility'],
              'version': {'target': 'airoha/an7581', 'board': 'gemtek_xr1710g' + ('-ubi' if layout == 'ubi' else '')}}
    if layout == 'ubi':
        result['new_supported_devices'] = [board]
    return result


def fit(nodes, meta, bad_hash=False, *, boot_recovery=False):
    payloads = {'kernel-1': ('kernel', b'public synthetic kernel'), 'rootfs-1': ('filesystem', b'public synthetic rootfs'), 'fdt-1': ('flat_dt', tree(nodes))}
    outer = {'/configurations': {'default': text('config-1')}, '/configurations/config-1': {'fdt': text('fdt-1'), 'kernel': text('kernel-1'), 'loadables': text('rootfs-1')}}
    if boot_recovery:
        payload_hashes = (hashlib.sha256(payloads[name][1]).hexdigest()
                          for name in ('kernel-1', 'fdt-1', 'rootfs-1'))
        image_id = hashlib.sha256(('\n'.join(payload_hashes) + '\n').encode()).hexdigest()
        outer['/configurations/config-1'].update({
            'dictxiong,boot-recovery-protocol': cell(1),
            'dictxiong,boot-recovery-image': text(image_id),
        })
    for name, (kind, data) in payloads.items():
        path = '/images/' + name
        outer[path] = {'type': text(kind), 'data': data}
        outer[path + '/hash-1'] = {'algo': text('sha256'), 'value': hashlib.sha256(data).digest() if not (bad_hash and name == 'kernel-1') else b'\0' * 32}
    raw = tree(outer); body = b'\0' * 8 + json.dumps(meta).encode()
    prefix = raw + body
    return prefix + struct.pack('>IIB3xI', 0x46577830, zlib.crc32(prefix) ^ 0xffffffff, 1, len(body) + 16)


def module(vermagic='6.18.55 SMP mod_unload aarch64', machine=183):
    names = b'\0.shstrtab\0.modinfo\0'
    modinfo = b'license=GPL\0vermagic=' + vermagic.encode() + b'\0'
    table_offset = (64 + len(names) + len(modinfo) + 7) & ~7
    ident = b'\x7fELF' + bytes([2, 1, 1]) + b'\0' * 9
    header = ident + struct.pack('<HHIQQQIHHHHHH', 1, machine, 1, 0, 0, table_offset, 0, 64, 0, 0, 64, 3, 1)
    data = header + names + modinfo
    data += b'\0' * (table_offset - len(data))
    data += b'\0' * 64
    data += struct.pack('<IIQQQQIIQQ', 1, 3, 0, 0, 64, len(names), 0, 0, 1, 0)
    data += struct.pack('<IIQQQQIIQQ', 11, 1, 0, 0, 64 + len(names), len(modinfo), 0, 0, 1, 0)
    return data


class ImageChecks(unittest.TestCase):
    def test_selected_verified_rootfs_export_is_unique_private_and_exclusive(self):
        image = fit(device(), metadata()); sink = {}
        report = check.check_image(image, 'legacy', rootfs_sink=sink)
        self.assertEqual(sink['payload'], b'public synthetic rootfs')
        self.assertEqual(report['selected_rootfs']['sha256'], hashlib.sha256(sink['payload']).hexdigest())
        with tempfile.TemporaryDirectory(prefix='dicttech-rootfs-export-') as temp:
            source = Path(temp) / 'image.itb'; destination = Path(temp) / 'root.squashfs'; source.write_bytes(image)
            from unittest.mock import patch
            argv = ['check-image.py', '--layout', 'legacy', '--image', str(source), '--rootfs-image-output', str(destination)]
            with patch.object(check.sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()):
                check.main()
            self.assertEqual(destination.read_bytes(), sink['payload'])
            self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
            with patch.object(check.sys, 'argv', argv):
                with self.assertRaises(FileExistsError):
                    check.main()
            destination.unlink(); source.write_bytes(fit(device(), metadata(), bad_hash=True))
            with patch.object(check.sys, 'argv', argv):
                with self.assertRaises(check.ImageError):
                    check.main()
            self.assertFalse(destination.exists())

    def test_module_vermagic_consistency_and_aarch64_architecture(self):
        with tempfile.TemporaryDirectory(prefix='dicttech-kmod-fixture-') as temp:
            root = Path(temp); modules = root / 'lib/modules/6.18.55'; modules.mkdir(parents=True)
            (modules / 'first.ko').write_bytes(module())
            (modules / 'second.ko').write_bytes(module())
            self.assertEqual(check.check_modules(root, '6.18.55')['modules_checked'], 2)
            (modules / 'second.ko').write_bytes(module('6.18.44 SMP mod_unload aarch64'))
            with self.assertRaisesRegex(check.ImageError, 'mixes'):
                check.check_modules(root)
            (modules / 'second.ko').write_bytes(module(machine=62))
            with self.assertRaisesRegex(check.ImageError, 'not AArch64'):
                check.check_modules(root)

    def test_legacy_and_ubi_are_separate_valid_profiles(self):
        for layout in ('legacy', 'ubi'):
            report = check.check_image(fit(device(layout), metadata(layout)), layout)
            self.assertTrue(report['passed']); self.assertEqual(report['factory_cell_format'], layout)
            self.assertEqual(report['i2c_hwmon']['compatible'], 'airoha,an7581-i2c')

    def test_compiled_fit_requires_supported_i2c_and_enabled_nct7802(self):
        i2c = '/soc/i2c0@1fbf8000'; monitor = i2c + '/hwmon@2e'
        for layout in ('legacy', 'ubi'):
            for mutate in ('vendor-driver', 'window', 'missing-monitor', 'address',
                           'monitor-driver', 'disabled-controller', 'disabled-monitor', 'disabled-parent'):
                with self.subTest(layout=layout, mutate=mutate):
                    nodes = device(layout)
                    if mutate == 'vendor-driver':
                        nodes[i2c]['compatible'] = text('airoha,airoha-i2c')
                    elif mutate == 'window':
                        nodes[i2c]['reg'] = cell(0, 0x1fbf8100, 0, 0x100)
                    elif mutate == 'missing-monitor':
                        del nodes[monitor]
                    elif mutate == 'address':
                        nodes[monitor]['reg'] = cell(0x2f)
                    elif mutate == 'monitor-driver':
                        nodes[monitor]['compatible'] = text('nuvoton,nct6775')
                    elif mutate == 'disabled-controller':
                        nodes[i2c]['status'] = text('disabled')
                    elif mutate == 'disabled-monitor':
                        nodes[monitor]['status'] = text('disabled')
                    else:
                        nodes['/soc'] = {'status': text('disabled')}
                    with self.assertRaisesRegex(check.ImageError, 'I2C0'):
                        check.check_image(fit(nodes, metadata(layout)), layout)

    def test_legacy_inspection_accepts_previous_binding_and_missing_variant(self):
        nodes = device()
        nodes['/soc/i2c0@1fbf8000']['compatible'] = text('mediatek,mt7621-i2c')
        report = check.check_image(fit(nodes, metadata(), boot_recovery=True), 'legacy')
        self.assertEqual(report['i2c_hwmon']['compatible'], 'mediatek,mt7621-i2c')
        meta = dict(metadata(), firmware_variant='ap')
        with self.assertRaisesRegex(check.ImageError, 'I2C0'):
            check.check_image(fit(nodes, meta, boot_recovery=True), 'legacy', role='ap')

    def test_role_requires_a_matching_variant(self):
        for role, opposite in (('ap', 'router'), ('gateway', 'ap')):
            for variant in (None, opposite, 'gateway', '', 1):
                with self.subTest(role=role, variant=variant):
                    meta = metadata()
                    if variant is not None:
                        meta['firmware_variant'] = variant
                    with self.assertRaisesRegex(check.ImageError, 'firmware_variant'):
                        check.check_image(fit(device(), meta, boot_recovery=True), 'legacy', role=role)

    def test_copper_ethernet_uses_factory_macs_and_mt7996_npu(self):
        eth = '/soc/ethernet@1fb50000'
        for path, key, value, error in (
            (eth, 'airoha,pon-compat', b'', 'PON'),
            (eth + '/ethernet@2', 'airoha,pon-data-path', b'', 'PON'),
            ('/soc/ethernet@1fb64000', 'status', text('okay'), 'PON'),
            ('/soc/pcs@1fa08000', 'status', text('disabled'), 'GDM2'),
            (eth + '/ethernet@4', 'pcs-handle', cell(65), 'GDM4'),
            (eth + '/ethernet@2', 'phy-mode', text('2500base-x'), 'GDM2'),
            (eth + '/ethernet@1', 'nvmem-cells', cell(62, 0), 'GDM1'),
            (eth + '/ethernet@2', 'nvmem-cells', cell(62, 0), 'GDM2'),
            (eth + '/ethernet@4', 'nvmem-cells', b'', 'GDM4'),
            ('/soc/npu@1e900000', 'firmware-name', text('other'), 'NPU'),
            (eth, 'airoha,npu', cell(99), 'NPU'),
        ):
            with self.subTest(path=path, key=key):
                nodes = device()
                nodes[path][key] = value
                with self.assertRaisesRegex(check.ImageError, error):
                    check.check_image(fit(nodes, metadata()), 'legacy')

    def test_wrong_layout_metadata_is_rejected(self):
        with self.assertRaisesRegex(check.ImageError, 'compatibility'):
            check.check_image(fit(device('legacy'), metadata('ubi')), 'legacy')

    def test_rtd2_follows_the_board(self):
        nodes = device()
        del nodes['/soc/i2c0@1fbf8000/hwmon@2e/channel@2']
        with self.assertRaisesRegex(check.ImageError, 'RTD2'):
            check.check_tree(tree(nodes), 'legacy', current=True)
        check.check_tree(tree(nodes), 'legacy')

    def test_xr1710g_recovery_follows_layout_for_either_role(self):
        for layout in ('legacy', 'ubi'):
            expected = layout == 'legacy'
            for role in ('gateway', 'ap'):
                with self.subTest(layout=layout, role=role):
                    nodes, meta = device(layout), metadata(layout)
                    meta['firmware_variant'] = 'ap' if role == 'ap' else 'router'
                    image = fit(nodes, meta, boot_recovery=expected)
                    self.assertIs(check.check_image(image, layout, role=role)['boot_recovery'], expected)
                    with self.assertRaisesRegex(check.ImageError, 'FIT boot recovery support'):
                        check.check_image(fit(nodes, meta, boot_recovery=not expected), layout, role=role)

    def test_vendor_layout_requires_matching_board_phy_and_recovery(self):
        for model in ('w1700k', 'w1701k'):
            with self.subTest(model=model):
                self.check_vendor_layout(model)

    def check_vendor_layout(self, model):
        board = f'gemtek,{model}-ubi'
        nodes = device('legacy')
        rtd2 = '/soc/i2c0@1fbf8000/hwmon@2e/channel@2'
        del nodes[rtd2]
        nodes['/']['compatible'] = text(board) + text('airoha,an7581')
        table = '/soc/nand/partitions'
        for part in ('bootloader@0', 'uenv@200000', 'dsd@400000'):
            del nodes[table + '/' + part]
        nodes[table + '/vendor@0'] = {
            'label': text('vendor'), 'reg': cell(0, 0x600000), 'read-only': b'',
        }
        meta = metadata('ubi')
        meta['new_supported_devices'] = [board]
        meta['version']['board'] = board.replace(',', '_')
        if model == 'w1700k':
            nodes['/aliases'] = {'serial1': text('/soc/serial@1fbf0300'), 'serial2': text('/soc/serial@1fbe1000')}
            nodes['/soc/serial@1fbf0300'] = {'compatible': text('airoha,en7523-uart'), 'clock-frequency': cell(7372800)}
            nodes['/soc/serial@1fbe1000'] = {'compatible': text('airoha,an7581-hsuart'), 'clock-frequency': cell(14745600)}
            bad = copy.deepcopy(nodes)
            bad['/soc/serial@1fbe1000']['clock-frequency'] = cell(7372800)
            with self.assertRaisesRegex(check.ImageError, 'serial2'):
                check.check_tree(tree(bad), 'ubi', device=model, current=True)
            bad = copy.deepcopy(nodes)
            bad['/aliases']['serial1'] = bad['/aliases']['serial2']
            with self.assertRaisesRegex(check.ImageError, 'serial1'):
                check.check_tree(tree(bad), 'ubi', device=model, current=True)
        if model == 'w1701k':
            for port in (2, 4):
                nodes[f'/soc/ethernet@1fb50000/ethernet@{port}']['phy-mode'] = text('2500base-x')
            nodes['/soc/ethernet@1fb50000/ethernet@2']['nvmem-cells'] = cell(62, 5)
        for role in ('gateway', 'ap'):
            with self.subTest(role=role):
                meta['firmware_variant'] = 'ap' if role == 'ap' else 'router'
                report = check.check_image(fit(nodes, meta, boot_recovery=True), 'ubi', device=model, role=role)
                self.assertEqual(report['factory_cell_format'], f'{model}-ubi')
                self.assertTrue(report['boot_recovery'])
                with self.assertRaisesRegex(check.ImageError, 'FIT boot recovery support'):
                    check.check_image(fit(nodes, meta), 'ubi', device=model, role=role)
        if model == 'w1701k':
            nodes[rtd2] = {'reg': cell(2), 'status': text('disabled')}
            with self.assertRaisesRegex(check.ImageError, 'RTD2'):
                check.check_tree(tree(nodes), 'ubi', device=model, current=True)
            del nodes[rtd2]
        with self.assertRaisesRegex(check.ImageError, 'supported device'):
            check.check_image(fit(nodes, meta), 'ubi')
        other = 'w1701k' if model == 'w1700k' else 'w1700k'
        with self.assertRaisesRegex(check.ImageError, 'supported device'):
            check.check_image(fit(nodes, meta), 'ubi', device=other)
        with self.assertRaisesRegex(check.ImageError, 'Unsupported Full'):
            check.check_image(fit(nodes, meta), 'legacy', device=model)
        nodes['/soc/ethernet@1fb50000/ethernet@4']['phy-mode'] = text('sgmii')
        with self.assertRaisesRegex(check.ImageError, 'copper PHY'):
            check.check_image(fit(nodes, meta), 'ubi', device=model)
        wrong = device('ubi')
        wrong['/']['compatible'] = nodes['/']['compatible']
        with self.assertRaisesRegex(check.ImageError, 'NAND partitions'):
            check.check_image(fit(wrong, meta), 'ubi', device=model)

    def test_compiled_fit_rejects_retired_an7581_cpu_dvfs_bindings(self):
        for layout in ('legacy', 'ubi'):
            for props in ({'compatible': text('airoha,en7581-cpufreq')},
                          {'airoha,force-direct-pll': b''},
                          {'device_type': text('cpu'), 'operating-points-v2': cell(99)}):
                with self.subTest(layout=layout, props=props):
                    nodes = device(layout)
                    nodes['/retired-cpufreq'] = props
                    with self.assertRaisesRegex(check.ImageError, 'unsupported CPU DVFS'):
                        check.check_image(fit(nodes, metadata(layout)), layout)

    def test_merged_writable_vendor_is_rejected(self):
        nodes = device()
        for path in tuple(nodes):
            if path in ('/soc/nand/partitions/bootloader@0', '/soc/nand/partitions/uenv@200000', '/soc/nand/partitions/dsd@400000'):
                del nodes[path]
        nodes['/soc/nand/partitions/vendor@0'] = {'label': text('vendor'), 'reg': cell(0, 0x600000)}
        with self.assertRaisesRegex(check.ImageError, 'NAND partitions'):
            check.check_image(fit(nodes, metadata()), 'legacy')

    def test_partition_geometry_and_bootloader_write_protection_are_checked(self):
        for mutate in ('geometry', 'writeable'):
            nodes = device()
            if mutate == 'geometry':
                nodes['/soc/nand/partitions/ubi@700000']['reg'] = cell(0x20000, 0)
            else:
                del nodes['/soc/nand/partitions/bootloader@0']['read-only']
            with self.assertRaisesRegex(check.ImageError, 'NAND partitions'):
                check.check_image(fit(nodes, metadata()), 'legacy')

    def test_mixed_legacy_ubi_alias_is_rejected(self):
        image = fit(device(old_alias=True), metadata())
        with self.assertRaisesRegex(check.ImageError, 'aliases'):
            check.check_image(image, 'legacy')

    def test_rootdisk_and_calibration_format_are_checked(self):
        nodes = device(); nodes['/chosen']['rootdisk'] = cell(99)
        with self.assertRaisesRegex(check.ImageError, 'rootdisk'):
            check.check_image(fit(nodes, metadata()), 'legacy')
        nodes = device(); path = next(p for p in nodes if p.endswith('/cell0'))
        nodes[path]['reg'] = cell(0x5000, 0x1e00)
        with self.assertRaisesRegex(check.ImageError, 'EEPROM'):
            check.check_image(fit(nodes, metadata()), 'legacy')

    def test_whole_image_crc_and_individual_fit_hashes_are_checked(self):
        image = bytearray(fit(device(), metadata())); image[55] ^= 1
        with self.assertRaisesRegex(check.ImageError, 'CRC'):
            check.check_image(image, 'legacy')
        with self.assertRaisesRegex(check.ImageError, 'FIT image hash mismatch'):
            check.check_image(fit(device(), metadata(), bad_hash=True), 'legacy')


if __name__ == '__main__':
    unittest.main(verbosity=2)
