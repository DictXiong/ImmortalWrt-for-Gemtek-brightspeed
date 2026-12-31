#!/usr/bin/env python3
"""Check locked feeds, Full package selection and public release metadata."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
REQUIRED = {
    'wrtix-agent', 'xr1710g-full', 'xr1710g-cli', 'wrtmesh', 'wisp', 'luci-app-wisp', 'wpad-mesh-mbedtls', 'hostapd-utils', 'jq',
    'airoha-an7581-mt7996-board',
    'curl', 'coreutils-timeout', 'flock', 'umdns', 'arp-scan', 'arp-scan-database',
    'client-hints',
    'firewall4', 'kmod-nft-bridge',
    'kmod-nft-offload', 'luci-app-mlo', 'luci-app-airoha-fancontrol',
    'luci-app-airoha-npu', 'luci-theme-glass', 'dropbear', 'uhttpd',
    'acme-common', 'uacme', 'luci-app-acme', 'luci-i18n-acme-zh-cn',
    'luci-theme-maofan', 'luci-app-maofan', 'maofan-data', 'maofan-stun',
    'luci-i18n-base-zh-cn', 'luci-i18n-glass-zh-cn', 'luci-i18n-airoha-npu-zh-cn',
    'zsh', 'vim-full', 'tmux', 'less',
    'git-http', 'rsync', 'luci-app-airoha-factory',
    'luci-app-package-manager', 'luci-app-wifihistory',
    'luci-i18n-airoha-factory-zh-cn', 'luci-i18n-package-manager-zh-cn',
    'luci-i18n-wifihistory-zh-cn', 'dnsmasq', 'odhcpd-ipv6only',
    'ppp', 'ppp-mod-pppoe', 'luci-proto-ppp', 'kmod-crypto-hw-eip93',
    'kmod-crypto-cbc', 'kmod-crypto-ctr', 'kmod-crypto-ecb',
    'kmod-tun', 'openvpn-openssl', 'luci-proto-openvpn',
    'bridger', 'kmod-sched-cake', 'kmod-tcp-bbr', 'tc-full',
    'kmod-nfnetlink-queue', 'kmod-nft-queue',
}
BLE_PACKAGES = {'ble-gateway', 'luci-app-ble-gateway', 'luci-i18n-ble-gateway-zh-cn',
                'libmosquitto-ssl', 'libcares'}
GPS_PACKAGES = {'gpsd', 'gpsd-utils', 'luci-app-gps', 'luci-i18n-gps-zh-cn'}
FORBIDDEN = {
    # The AN7581 baseline keeps the boot firmware clock after CPU DVFS faults.
    'cpufreq',
    'airoha-pon-link-watchdog', 'kmod-airoha-xpon', 'airoha-ponctl',
    'airoha-pond', 'airoha-pon-debug', 'luci-app-pon-status', 'luci-app-onu',
    'kmod-airoha-pon-frontend', 'kmod-airoha-en7572', 'kmod-airoha-paged-bosa',
    # Full initializes both roles itself and uses the pinned wrtix / wrtmesh sources.
    'naoki66-ap-defaults', 'naoki66-proxy-preserve', 'ac-agent', 'luci-app-ac-agent',
    'luci-app-naoki66-ota', 'luci-app-naoki66-netmode', 'luci-app-naoki66-overview',
    'luci-app-naoki66-fancontrol', 'luci-app-device-gateway', 'luci-theme-naoki66',
    'luci-app-naoki66-iptvserver', 'rtp2httpd', 'honk', 'luci-app-honk',
    'acme-acmesh', 'ustp',
    'xr-roaming', 'ap-profile', 'dicttech-setup', 'cli-profile', 'usteer', 'dawn', 'luci-app-usteer', 'luci-app-dawn', 'miniupnpd',
    'miniupnpd-nftables', 'luci-app-upnp', 'lucky', 'luci-app-lucky',
    'watchcat', 'luci-app-watchcat', 'luci-app-autoreboot', 'ttyd',
    'luci-app-ttyd', 'ddns-scripts', 'luci-app-ddns',
    'dnsmasq-full', 'odhcpd', 'easytier',
    'luci-app-easytier', 'luci-app-ssr-plus', 'luci-app-openclash',
    'luci-app-passwall', 'luci-app-passwall2', 'default-settings',
    'default-settings-chn', 'autosamba', 'automount',
    'squeezelite-custom', 'squeezelite-dynamic', 'squeezelite-full', '3proxy',
}


def git(*args, cwd=ROOT):
    return subprocess.check_output(['git', '-C', str(cwd), *args], text=True).strip()


def feeds():
    rows = []
    for line in (ROOT / 'configs/dicttech-feeds.conf').read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        fields = line.split()
        if fields[1].startswith('--directory='):
            directory = fields[1].split('=', 1)[1]
            _, _, name, source = fields
        else:
            _, name, source = fields
            directory = name
        url, revision = source.rsplit('^', 1)
        if not re.fullmatch('[0-9a-f]{40}', revision):
            raise ValueError('Unpinned feed: ' + name)
        path = ROOT / 'feeds' / directory
        if git('rev-parse', 'HEAD', cwd=path) != revision:
            raise ValueError('Wrong feed revision: ' + name)
        rows.append({'name': name, 'url': url, 'revision': revision,
                     'directory': directory})
    return rows


LOCAL_FEEDS = ('wrtix', 'wrtmesh')


def local_feed_source(name, source_root=ROOT):
    spec = importlib.util.spec_from_file_location('pinned_feed_source', source_root / 'scripts/dicttech/wrtix-source.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    pin = json.loads((source_root / f'configs/{name}-source.json').read_text())
    if set(pin) != {'schema_version', 'revision', 'archive_sha256'} or pin['schema_version'] != 1 or not re.fullmatch('[0-9a-f]{40}', pin['revision']) or not re.fullmatch('[0-9a-f]{64}', pin['archive_sha256']):
        raise ValueError(f'Invalid {name} source pin')
    metadata = json.loads((source_root / f'bin/dicttech-{name}-source.json').read_text())
    if hashlib.sha256((source_root / f'bin/dicttech-{name}-source.tar').read_bytes()).hexdigest() != pin['archive_sha256']:
        raise ValueError(f'{name} source archive differs from its pin')
    directory = source_root / f'tmp/{name}-sources' / pin['revision']
    if metadata != {**pin, 'tree_sha256': module.inventory(directory)} or not directory.is_dir() or directory.is_symlink():
        raise ValueError(f'Materialized {name} feed differs from its verified source')
    feed = source_root / f'feeds/{name}'
    if not feed.is_symlink() or feed.resolve() != directory.resolve():
        raise ValueError(f'{name} feed does not point to the verified snapshot')
    return directory, metadata


def config(path, layout, *, generated=False, device='xr1710g'):
    values = dict(re.findall(r'^(CONFIG_[A-Za-z0-9_-]+)=(.*)$', path.read_text(), re.M))
    required, forbidden = REQUIRED, FORBIDDEN
    if generated:
        if device == 'w1700k':
            required = REQUIRED | GPS_PACKAGES | BLE_PACKAGES
        else:
            forbidden = FORBIDDEN | GPS_PACKAGES | BLE_PACKAGES
    missing = sorted(p for p in required if values.get('CONFIG_PACKAGE_' + p) != 'y')
    extra = sorted(p for p in forbidden if values.get('CONFIG_PACKAGE_' + p) == 'y')
    if values.get('CONFIG_BRIDGER_CLIENT_BRIDGE') in ('y', 'm'):
        raise ValueError('Full does not use bridger client MAC translation')
    if missing or extra:
        raise ValueError('Full package policy mismatch: ' + json.dumps({'missing': missing, 'forbidden': extra}))
    if any(values.get(option) != 'y' for option in (
        'CONFIG_KERNEL_DEBUG_INFO', 'CONFIG_KERNEL_DEBUG_INFO_BTF',
    )) or any(values.get(option) == 'y' for option in (
        'CONFIG_KERNEL_DEBUG_INFO_REDUCED', 'CONFIG_KERNEL_MODULE_ALLOW_BTF_MISMATCH',
    )):
        raise ValueError('Full BTF configuration mismatch')
    if generated and any(values.get(option) != 'y' for option in (
        'CONFIG_KERNEL_DEBUG_INFO_BTF_MODULES', 'CONFIG_DWARVES',
    )):
        raise ValueError('Generated Full config is missing module BTF or dwarves')
    if (device, layout) not in {('xr1710g', 'legacy'), ('xr1710g', 'ubi'), ('w1700k', 'ubi'), ('w1701k', 'ubi')}:
        raise ValueError('Unsupported Full device and layout')
    expected = 'CONFIG_TARGET_airoha_an7581_DEVICE_gemtek_' + device + ('-ubi' if layout == 'ubi' else '')
    selected = {key for key, value in values.items()
                if key.startswith('CONFIG_TARGET_airoha_an7581_DEVICE_') and value == 'y'}
    if selected != {expected}:
        raise ValueError('Generated Full config does not select only the requested device and layout')
    return {'layout': layout, 'required_packages': sorted(required),
            'config_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--feeds-only', action='store_true')
    parser.add_argument('--config', type=Path, default=ROOT / '.config')
    parser.add_argument('--device', choices=['xr1710g', 'w1700k', 'w1701k'], default='xr1710g')
    parser.add_argument('--layout', choices=['legacy', 'ubi'], default='legacy')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = {'schema_version': 1, 'feeds': feeds(), **{name: local_feed_source(name)[1] for name in LOCAL_FEEDS}}
    if not args.feeds_only:
        result.update(config(args.config, args.layout, generated=True, device=args.device))
        result['source_revision'] = git('rev-parse', 'HEAD')
        result['source_date_epoch'] = int(git('show', '-s', '--format=%ct', 'HEAD'))
        result['source_dirty'] = bool(git('status', '--porcelain'))
    text = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
