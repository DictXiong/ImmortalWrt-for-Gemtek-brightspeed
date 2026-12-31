#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise cache selection and restoration without Docker or real firmware."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
spec = importlib.util.spec_from_file_location('build_local', Path(__file__).resolve().parents[1]/'build-local.py')
local = importlib.util.module_from_spec(spec)
spec.loader.exec_module(local)


class LocalBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.b = local.Build(root/'runs/fixture', 'image-a', True)
        self.src = self.b.work/'ap/source'
        (self.src/'tools/llvm-bpf').mkdir(parents=True)
        (self.src/'toolchain').mkdir()
        (self.src/'tools/llvm-bpf/Makefile').write_text('LLVM')
        (self.src/'toolchain/Makefile').write_text('GCC')
        (self.src/'.gitignore').write_text('.config\nstaging_dir/\n')
        local.run('git', 'init', '-q', self.src)
        self.commit()
        self.config = self.src/'.config'
        self.config.write_text(
            'CONFIG_GCC_VERSION="15.3.0"\nCONFIG_TARGET_ARCH_PACKAGES="aarch64_cortex-a53"\n'
            'CONFIG_LIBC="musl"\nCONFIG_USE_LLVM_BUILD=y\nCONFIG_TARGET_airoha_an7581=y\n'
            'CONFIG_TARGET_airoha_an7581_DEVICE_gemtek_xr1710g=y\n'
            'CONFIG_PACKAGE_kmod-phy-realtek=y\nCONFIG_XR1710G_DEFAULT_ROLE_AP=y\n'
            'CONFIG_VERSION_CODE="old"\n')

    def commit(self):
        local.git(self.src, 'add', '.')
        local.git(self.src, '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid',
                  '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')

    def test_compatible_device_role_and_version(self):
        key = self.b.cache_entry('ap')
        self.config.write_text(self.config.read_text().replace('xr1710g', 'w1701k-ubi')
                               .replace('CONFIG_XR1710G_DEFAULT_ROLE_AP=y', '')
                               .replace('phy-realtek', 'phy-airoha-en8811h').replace('old', 'new'))
        self.assertEqual(key, self.b.cache_entry('ap'))

    def test_w1700k_roles_phy_and_gps_share_the_toolchain(self):
        self.assertEqual(set(local.VARIANTS), {f'{board}-{role}' for role in ('gateway', 'ap')
                                               for board in ('xr1710g', 'w1700k', 'w1701k')})
        key = self.b.cache_entry('ap')
        self.config.write_text(self.config.read_text().replace('xr1710g', 'w1700k-ubi') +
                               'CONFIG_DEFAULT_rtl8261c-firmware=y\nCONFIG_PACKAGE_rtl8261c-firmware=y\n'
                               'CONFIG_PACKAGE_ble-gateway=y\n'
                               'CONFIG_PACKAGE_luci-app-ble-gateway=y\n'
                               'CONFIG_PACKAGE_luci-i18n-ble-gateway-zh-cn=y\n'
                               'CONFIG_PACKAGE_libmosquitto-ssl=y\n'
                               'CONFIG_PACKAGE_libcares=y\n'
                               'CONFIG_PACKAGE_gpsd=y\nCONFIG_PACKAGE_gpsd-utils=y\n'
                               'CONFIG_PACKAGE_luci-app-gps=y\nCONFIG_PACKAGE_luci-i18n-gps-zh-cn=y\n'
                               'CONFIG_PACKAGE_ucode-mod-socket=y\nCONFIG_PACKAGE_libusb-1.0=y\n')
        self.assertEqual(key, self.b.cache_entry('ap'))

    def test_changed_config_image_and_sources(self):
        key = self.b.cache_entry('ap')
        self.b.image = 'image-b'
        self.assertNotEqual(key, self.b.cache_entry('ap'))
        self.b.image = 'image-a'
        config = self.config.read_text()
        for field in ('15.3.0', 'musl', 'cortex-a53'):
            self.config.write_text(config.replace(field, 'other'))
            self.assertNotEqual(key, self.b.cache_entry('ap'))
        self.config.write_text(config)
        for name in ('tools/llvm-bpf', 'toolchain'):
            (self.src/name/'Makefile').write_text('new')
            with self.assertRaisesRegex(ValueError, 'Dirty'):
                self.b.cache_entry('ap')
            self.commit()
            new = self.b.cache_entry('ap')
            self.assertNotEqual(key, new)
            key = new

    def test_kernel_headers_invalidate_toolchain(self):
        initial = self.b.cache_entry('ap')
        linux = self.src/'target/linux/generic'
        linux.mkdir(parents=True)
        (linux/'kernel-6.18').write_text('LINUX_VERSION-6.18 = .66')
        self.commit()
        self.assertNotEqual(initial, self.b.cache_entry('ap'))

    def test_prebuilt_llvm_separates_cache_by_release_digest(self):
        source = self.b.cache_entry('ap')
        self.config.write_text(self.config.read_text().replace('USE_LLVM_BUILD', 'USE_LLVM_PREBUILT'))
        with mock.patch.object(local.llvm_bpf, 'pin', return_value={'sha256': '1'*64}):
            first = self.b.cache_entry('ap')
        with mock.patch.object(local.llvm_bpf, 'pin', return_value={'sha256': '2'*64}):
            second = self.b.cache_entry('ap')
        self.assertNotEqual(source, first)
        self.assertNotEqual(first, second)

    def test_damaged_cache_fails_before_extraction(self):
        entry, inputs = self.b.cache_entry('ap')
        entry.mkdir(parents=True)
        (entry/'manifest.json').write_text(json.dumps(dict(inputs=inputs, sha256='bad')))
        (entry/'tools.tar.zst').write_bytes(b'incomplete')
        with self.assertRaisesRegex(ValueError, 'Invalid toolchain cache'):
            self.b.restore_tools('ap', entry)
        self.assertFalse((self.src/'staging_dir').exists())

    def test_offline_feed_miss(self):
        (self.b.controller/'configs').mkdir(parents=True)
        (self.b.controller/'configs/dicttech-feeds.conf').write_text(
            'src-git --directory=luci-theme-glass glass https://example.invalid/test.git^' + 'a'*40 + '\n')
        with self.assertRaisesRegex(ValueError, 'Missing local feed: luci-theme-glass'):
            self.b.update_feeds()


if __name__ == '__main__':
    unittest.main()
