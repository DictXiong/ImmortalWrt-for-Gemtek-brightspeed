#!/usr/bin/env python3
"""Run synthetic WISP tests in real ucode with private UCI paths.

Pass --ucode 'qemu-aarch64 -L /rootfs /rootfs/usr/bin/ucode -L /rootfs/usr/lib/ucode'
to exercise the firmware's own ucode and libuci. Use absolute paths.
"""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ucode', default='ucode')
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    source = (here.parent / 'files/usr/share/ucode/wisp/catalog.uc').read_text()
    with tempfile.TemporaryDirectory(prefix='wisp-test-') as name:
        root = Path(name).resolve()
        for literal, directory in [("'/etc/config'", 'config'), ("'/tmp/.uci'", 'delta')]:
            if source.count(literal) != 1:
                raise RuntimeError('Check the UCI paths before running the test')
            (root / directory).mkdir()
            source = source.replace(literal, json.dumps(str(root / directory)))
        (root / 'subject.uc').write_text(source)
        (root / 'wisp').mkdir()
        (root / 'wisp/eap.uc').write_bytes((here.parent / 'files/usr/share/ucode/wisp/eap.uc').read_bytes())
        (root / 'test.uc').write_text((here / 'catalog.uc').read_text())
        result = subprocess.run(shlex.split(args.ucode) + ['-L', str(root), 'test.uc'], cwd=root,
                                text=True, capture_output=True, timeout=60)
        if result.returncode or result.stderr or not result.stdout.startswith('PASS '):
            raise SystemExit(result.stderr or 'Catalog test failed')
        print(result.stdout, end='')


if __name__ == '__main__':
    main()
