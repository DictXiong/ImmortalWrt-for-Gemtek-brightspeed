#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline checks for the host LLVM release boundary."""
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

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


if __name__ == '__main__':
    unittest.main()
