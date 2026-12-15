#!/usr/bin/env python3
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise upgrade scripts with the image's ARM64 shell and isolated files."""
import hashlib
from pathlib import Path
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


if __name__ == '__main__':
    ROOT = Path(sys.argv.pop(1)).resolve(strict=True)
    unittest.main()
