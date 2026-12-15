#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
"""Compile the patched cfg80211 and dnsmasq paths on the build host.

Pass the target build directory after package preparation or make world.
No network devices, system clock changes or root permissions are needed.
"""

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', type=Path)
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    target = args.target.resolve()
    tests = Path(__file__).resolve().parent
    backports, = target.glob('linux-airoha_an7581/mac80211-regular/backports-*/net/wireless/nl80211.c')
    leases, = target.glob('dnsmasq-nodhcpv6/dnsmasq-*/src/lease.c')
    source = backports.read_text()
    begin = source.index('static int nl80211_put_mld_signal(')
    end = source.index('\n}\n', begin)
    cc = shlex.split(os.environ.get('CC_FOR_BUILD', 'cc'))
    cc.extend(['-std=gnu11', '-O1', '-g', '-ffunction-sections', '-Wl,--gc-sections'])
    if args.sanitize:
        cc.extend(['-fsanitize=address,undefined', '-fno-sanitize-recover=all'])

    with tempfile.TemporaryDirectory(prefix='network-patches-') as directory:
        work = Path(directory)
        (work / 'mld.h').write_text(source[begin:end + 3])
        for name, flags in [
            ('mlo_signal', ['-I.', '-I', backports.parents[2] / 'include/uapi']),
            ('dnsmasq_clock', ['-DNO_DHCP6', '-I', leases.parent]),
        ]:
            exe = work / name
            subprocess.run([*cc, *flags, tests / f'test_{name}.c', '-o', exe], cwd=work, check=True)
            subprocess.run([exe], cwd=work, check=True)
            print(f'PASS {name}')


if __name__ == '__main__':
    main()
