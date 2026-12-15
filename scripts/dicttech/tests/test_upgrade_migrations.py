#!/usr/bin/env python3
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise upgrade scripts with the image's ARM64 shell and isolated files."""
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


class UpgradeMigrations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='upgrade-migrations-')
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def run_ash(self, script):
        return subprocess.run(
            ['qemu-aarch64', '-L', ROOT, ROOT / 'bin/busybox', 'ash', '-c', script],
            cwd=self.work, text=True, capture_output=True, check=True,
        ).stdout

    def test_profile(self):
        # This is the unmodified /etc/profile from the 20261215 Full image.
        shipped = (Path(__file__).parent / 'fixtures/immortalwrt-20261215.profile').read_bytes()
        self.assertEqual(hashlib.sha256(shipped).hexdigest(),
                         '41c44338dbf5c289c946364ca8645312496e1c660ef2e5bc91994c5690b880f9')
        functions = (ROOT / 'lib/functions.sh').read_text()
        start = functions.index('profile_migrate() {')
        migrate = functions[start:functions.index('\n}', start) + 2]
        notice = (ROOT / 'usr/lib/profile.d/10-legacy-profile.sh').read_text()
        script = (migrate + '\nprofile_migrate ./new || exit 1\n' + notice + '\nexit 0').replace(
            '/etc/profile', './profile')
        new = (ROOT / 'etc/profile').read_bytes()
        self.assertIn(b'/usr/lib/profile.d', new)
        (self.work / 'new').write_bytes(new)
        profile = self.work / 'profile'
        saved = self.work / 'profile.d/profile.legacy'
        saved.parent.mkdir()
        path_only = shipped.replace(b'export PATH="', b'export PATH="/opt/bin:')
        self.assertNotEqual(path_only, shipped)
        customized = shipped + b'alias example="echo example"\n'
        for label, old, prior, expected in [
            ('stock', shipped, None, None),
            ('earlier backup', shipped, b'prior edit', b'prior edit'),
            ('PATH only', path_only, None, path_only),
            ('customized', customized, None, customized),
            ('already migrated', new, customized, customized),
        ]:
            with self.subTest(label):
                profile.write_bytes(old)
                saved.unlink(missing_ok=True)
                if prior is not None:
                    saved.write_bytes(prior)
                output = self.run_ash(script)
                self.assertEqual(profile.read_bytes(), new)
                self.assertEqual(saved.read_bytes() if saved.exists() else None, expected)
                if expected is None:
                    self.assertEqual(output, '')
                else:
                    self.assertIn('Your modified copy', output)

        # Two independent edits must survive without overwriting the earlier one.
        profile.write_bytes(path_only)
        saved.write_bytes(customized)
        self.assertIn('Your modified copy', self.run_ash(script))
        self.assertEqual(profile.read_bytes(), new)
        self.assertEqual(saved.read_bytes(), customized)
        extra, = saved.parent.glob('profile.legacy.*')
        self.assertNotEqual(extra.suffix, '.sh')
        self.assertEqual(extra.read_bytes(), path_only)
        saved.unlink()
        self.assertIn('profile.legacy.*', self.run_ash(script))
        saved.write_bytes(customized)

        # Never install the new profile after a failed backup.
        for tool in ('mkdir', 'mktemp', 'mv'):
            with self.subTest(tool):
                profile.write_bytes(customized)
                failing = f'{tool}() {{ return 1; }}\n' + script
                with self.assertRaises(subprocess.CalledProcessError):
                    self.run_ash(failing)
                self.assertEqual(profile.read_bytes(), customized)
                self.assertEqual(saved.read_bytes(), customized)

    def test_odhcpd(self):
        def command(*args):
            return shlex.join(['qemu-aarch64', '-L', str(ROOT), *map(str, args)])

        # Use the built UCI client. A syntactically equivalent rewrite would
        # still change the managed file's byte digest.
        (self.work / 'updates').mkdir()
        (self.work / 'overrides').mkdir()
        (self.work / 'board.json').write_text('{"network":{"lan":{"protocol":"static"}}}')
        marker = self.work / 'full'
        marker.touch()
        ledger = self.work / 'managed.json'
        dhcp = self.work / 'dhcp'
        uci = command(ROOT / 'sbin/uci', '-c', self.work, '-t', self.work / 'updates',
                      '-C', self.work / 'overrides')
        jshn = command(ROOT / 'usr/bin/jshn')
        jq = command(ROOT / 'usr/bin/jq')
        script = (ROOT / 'etc/uci-defaults/15_odhcpd').read_text()
        script = script.replace('/etc/config/dhcp', './dhcp').replace('/etc/board.json', './board.json')
        script = script.replace('/etc/xr1710g-full', './full').replace('/etc/wrtix/managed.json', './managed.json')
        script = script.replace('/usr/share/libubox/jshn.sh', shlex.quote(str(ROOT / 'usr/share/libubox/jshn.sh')))
        script = (f'uci() {{ {uci} "$@"; }}\njshn() {{ {jshn} "$@"; }}\njq() {{ {jq} "$@"; }}\n' + script)
        owner = dict(schema_version=1, kind='wrtix-owned-resources', files=['etc/config/dhcp'])
        ledger.write_text(json.dumps(owner))
        ledger.chmod(0o600)
        settings = "config odhcpd 'odhcpd'\n option maindhcp '0'\n option loglevel '4'\n"
        ap = """config dhcp 'lan'
 option interface 'lan'
 option ignore '1'
 option dhcpv4 'disabled'
 option dhcpv6 'disabled'
 option ra 'disabled'
 option ndp 'disabled'
""" + settings
        station = ap + " option piodir '/tmp/pio'\n option hostsdir '/tmp/hosts'\n"
        gateway = """config dnsmasq 'local'
 option leasefile '/tmp/dhcp.leases'
config dhcp 'lan'
 option interface 'lan'
 option dhcpv4 'server'
 option dhcpv6 'server'
 option ra 'server'
""" + settings
        for label, config in [('AP', ap), ('station', station), ('gateway', gateway),
                              ('custom directory', gateway + " option leasedir '/tmp/custom'\n")]:
            with self.subTest(label):
                dhcp.write_text(config)
                self.run_ash(script)
                self.assertEqual(dhcp.read_bytes(), config.encode())

        for label, inventory in [
            ('unmanaged', None),
            ('invalid JSON', '{'),
            ('other schema', json.dumps(dict(owner, schema_version=2))),
            ('wrong kind', json.dumps(dict(owner, kind='unknown'))),
            ('not an array', json.dumps(dict(owner, files='etc/config/dhcp'))),
            ('other paths', json.dumps(dict(owner, files=['etc/config/dhcp-extra']))),
            ('invalid entry', json.dumps(dict(owner, files=['etc/config/dhcp', 0]))),
            ('non-Full', json.dumps(owner)),
        ]:
            with self.subTest(label):
                ledger.unlink(missing_ok=True)
                if inventory is not None:
                    ledger.write_text(inventory)
                    ledger.chmod(0o600)
                if label == 'non-Full':
                    marker.unlink()
                dhcp.write_text(gateway)
                self.run_ash(script)
                self.assertIn("option leasedir '/tmp/odhcpd/leases'", dhcp.read_text())
                self.assertIn("option leasefile '/tmp/dhcp.leases'", dhcp.read_text())

        marker.touch()
        for label, config in [
            ('legacy file', ap + " option leasefile '/tmp/old'\n"),
            ('legacy trigger', ap + " option leasetrigger '/tmp/hook'\n"),
            ('fresh install', ''),
        ]:
            with self.subTest(label):
                dhcp.write_text(config)
                self.run_ash(script)
                result = dhcp.read_text()
                self.assertIn("option leasedir '/tmp/odhcpd/leases'", result)
                self.assertNotIn('option leasefile ', result)
                self.assertNotIn('option leasetrigger ', result)
                if label == 'fresh install':
                    self.assertIn("option dhcpv4 'server'", result)

        dhcp.write_text(ap + " option enable_tz '1'\n")
        self.run_ash(script)
        self.assertNotIn('option enable_tz ', dhcp.read_text())


if __name__ == '__main__':
    ROOT = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
