#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline checks for the host LLVM release boundary."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import llvm_bpf as llvm


class LLVMTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.info = llvm.recipe(llvm.ROOT)
        self.prefix = self.info['asset'].removesuffix('.tar.zst')
        self.archive = self.root/self.info['asset']
        self.dest = self.root/'llvm-bpf'

    def pack(self, extra=None):
        with tarfile.open(self.root/'tools.tar', 'w') as tar:
            alias = tarfile.TarInfo('llvm-bpf')
            alias.type, alias.linkname = tarfile.SYMTYPE, self.prefix
            tar.addfile(alias)
            version = self.info['version'].encode()
            member = tarfile.TarInfo(self.prefix+'/.llvm-version')
            member.size = len(version)
            tar.addfile(member, io.BytesIO(version))
            if extra:
                tar.addfile(extra)
        subprocess.run(['zstd', '-qf', self.root/'tools.tar', '-o', self.archive], check=True)
        self.info.update(sha256=llvm.sha256(self.archive), size=self.archive.stat().st_size)

    def test_only_matching_tool_tags(self):
        llvm.check_tag('llvm-bpf-22.1.3-r1', '22.1.3')
        for tag in ('20261219', 'llvm-bpf-22x1x3-r1', 'llvm-bpf-21.1.0-r1',
                    'llvm-bpf-22.1.3-r0', 'llvm-bpf-22.1.3-r1-other'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                llvm.check_tag(tag, '22.1.3')

    def test_native_layout_and_existing_install(self):
        self.pack()
        llvm.unpack(self.archive, self.dest, self.info)
        self.assertEqual((self.dest/'.llvm-version').read_text(), self.info['version'])
        self.assertFalse(self.dest.is_symlink())
        with self.assertRaisesRegex(ValueError, 'overwrite'):
            llvm.unpack(self.archive, self.dest, self.info)

    def test_archive_and_installed_hashes(self):
        self.pack()
        for key in ('sha256', 'tree_sha256'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                llvm.unpack(self.archive, self.dest, dict(self.info, **{key: '0'*64}))
            self.assertFalse(self.dest.exists())

    def test_reject_unsafe_tar_members(self):
        for name, target in [('other', None), (self.prefix+'/../../escaped', None),
                             (self.prefix+'/bin/clang', '/bin/true'),
                             (self.prefix+'/bin/tool', '../../escape')]:
            member = tarfile.TarInfo(name)
            if target:
                member.type, member.linkname = tarfile.SYMTYPE, target
            self.pack(member)
            with self.subTest(name=name), self.assertRaises(ValueError):
                llvm.unpack(self.archive, self.dest, self.info)
            self.assertFalse(self.dest.exists())
            self.assertFalse((self.root/'escaped').exists())

    def prepare_pin(self):
        self.pack()
        self.info.update(schema=1, repository='example/tools', commit='0'*40,
                         tag=f"llvm-bpf-{self.info['version']}-r1", run_id=1, attempt=1)
        tree = self.root/'unpacked'
        llvm.unpack(self.archive, tree, self.info)
        self.info['tree_sha256'] = llvm.tree_hash(tree)
        lock = self.root/'configs'/llvm.MANIFEST
        lock.parent.mkdir()
        lock.write_text(json.dumps(self.info))
        return lock

    def test_offline_miss_and_strict_mode(self):
        self.prepare_pin()
        with mock.patch.object(llvm, 'compatible', return_value=True), mock.patch.object(subprocess, 'run') as run:
            self.assertIsNone(llvm.select(self.root, self.root/'cache', 'source'))
            self.assertIsNone(llvm.select(self.root, self.root/'cache', 'auto', offline=True))
            with self.assertRaisesRegex(ValueError, 'offline cache'):
                llvm.select(self.root, self.root/'cache', 'prebuilt', offline=True)
            run.assert_not_called()

    def test_corrupt_download_is_not_cached(self):
        self.prepare_pin()
        cache = self.root/'cache'

        def corrupt(command, check):
            Path(command[command.index('-o')+1]).write_bytes(b'incomplete')

        with mock.patch.object(llvm, 'compatible', return_value=True), \
                mock.patch.object(subprocess, 'run', side_effect=corrupt):
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                llvm.select(self.root, cache, 'auto')
        self.assertFalse(list(cache.rglob('*.tar.zst')))

    def test_recipe_change_falls_back_before_downloading(self):
        self.prepare_pin()
        with mock.patch.object(llvm, 'recipe', return_value={'recipe_sha256': '0'*64}):
            self.assertIsNone(llvm.select(self.root, self.root/'cache', 'auto'))
            with self.assertRaisesRegex(ValueError, 'No pinned LLVM'):
                llvm.select(self.root, self.root/'cache', 'prebuilt')

    def test_download_once_verify_each_use_and_audit_the_install(self):
        self.prepare_pin()
        cache = self.root/'cache'

        def download(command, check):
            self.assertTrue(check)
            self.assertEqual(command[-1], 'https://github.com/example/tools/releases/download/'
                             + self.info['tag'] + '/' + self.info['asset'])
            Path(command[command.index('-o')+1]).write_bytes(self.archive.read_bytes())

        with mock.patch.object(llvm, 'compatible', return_value=True):
            with mock.patch.object(subprocess, 'run', side_effect=download) as fetch:
                chosen = llvm.select(self.root, cache, 'auto')
                self.assertEqual(llvm.select(self.root, cache, 'prebuilt', offline=True), chosen)
                fetch.assert_called_once()
            llvm.install(self.root, chosen)
            self.assertTrue(self.dest.is_dir())
            cfg = self.root/'.config'
            cfg.write_text('CONFIG_USE_LLVM_BUILD=y\nCONFIG_NEED_BPF_TOOLCHAIN=y\n')
            with self.assertRaisesRegex(ValueError, 'selection'):
                llvm.audit(self.root, self.root/'audit.json')
            cfg.write_text('CONFIG_USE_LLVM_PREBUILT=y\nCONFIG_NEED_BPF_TOOLCHAIN=y\n')
            (self.dest/'extra').write_text('not in pin')
            with self.assertRaisesRegex(ValueError, 'Unverified'):
                llvm.audit(self.root, self.root/'audit.json')
            chosen[0].write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                llvm.select(self.root, cache, 'auto', offline=True)


if __name__ == '__main__':
    unittest.main()
