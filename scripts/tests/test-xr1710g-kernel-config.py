#!/usr/bin/env python3
"""Exercise the actual target makefile's kernel configuration merge on Linux.

Run from a configured AN7581 build tree with its feeds installed.
"""
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYMBOLS = [
    f'CONFIG_{prefix}airoha_an7581_DEVICE_{device}'
    for prefix in ('TARGET_', 'TARGET_DEVICE_')
    for device in ('gemtek_xr1710g', 'gemtek_xr1710g-ubi', 'gemtek_w1700k-ubi', 'gemtek_w1701k-ubi')
]


def merged_config(selected):
    command = [
        'make', '-s', '-C', str(ROOT / 'target/linux/airoha'),
        f'TOPDIR={ROOT}', 'TARGET_BUILD=1',
        '--eval=print-test-kernel-config:;@$(LINUX_CONF_CMD)',
        'print-test-kernel-config',
    ]
    command += [f'{symbol}={"y" if symbol == selected else ""}' for symbol in SYMBOLS]
    result = subprocess.run(command, check=True, text=True, capture_output=True)
    return result.stdout.splitlines()


for selected in [None, *SYMBOLS]:
    config = merged_config(selected)
    expected = ('# CONFIG_AIROHA_PON_COMPAT is not set' if selected else
                'CONFIG_AIROHA_PON_COMPAT=y')
    assert expected in config, (selected, expected)
    for required in ('NET_AIROHA', 'NET_AIROHA_NPU', 'PCS_AIROHA_AN7581'):
        assert f'CONFIG_{required}=y' in config, (selected, required)
    print(f'{selected or "shared PON defaults"}: passed')
print(f'XR1710G, W1700K and W1701K kernel config merge: all {1 + len(SYMBOLS)} cases passed')
