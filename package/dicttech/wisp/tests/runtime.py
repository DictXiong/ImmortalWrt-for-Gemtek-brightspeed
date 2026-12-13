#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the installed WISP modules against private UCI files and a fake bus."""
import argparse
from pathlib import Path
import shlex
import subprocess
import tempfile


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ucode', default='ucode')
    parser.add_argument('--modules', type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    source = args.modules or here.parent / 'files/usr/share/ucode/wisp'
    with tempfile.TemporaryDirectory(prefix='wisp-integration-') as directory:
        root = Path(directory).resolve()
        for name in ['etc/config', 'etc/wrtix', 'var/run/wisp', 'var/run/uci', 'tmp/.uci', 'wisp']:
            (root / name).mkdir(parents=True)
        for module in ['link', 'policy', 'setup']:
            code = (source / f'{module}.uc').read_text()
            if module == 'setup':
                command = "system('/etc/init.d/firewall reload >/dev/null 2>&1')"
                if code.count(command) != 1:
                    raise ValueError('Review standalone provisioning before running this test')
                code = code.replace(command, "system('echo reload >> ./firewall-reloads')")
                code = code.replace('cursor()', f"cursor('{root}/etc/config', '{root}/tmp/.uci')")
            for name in ['etc', 'var/run', 'tmp/.uci']:
                code = code.replace(f"'/{name}/", f"'{root}/{name}/")
            (root / 'wisp' / f'{module}.uc').write_text(code)
        result = subprocess.run(shlex.split(args.ucode) + ['-L', directory, str(here / 'runtime.uc')],
                                cwd=root, text=True, capture_output=True, timeout=40)
        if result.returncode or result.stderr or not result.stdout.startswith('PASS '):
            raise SystemExit(result.stderr or 'WISP integration test failed')
        print(result.stdout, end='')


if __name__ == '__main__':
    run()
