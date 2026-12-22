#!/usr/bin/env python3
"""Verify a virgin firmware rootfs against the authoritative public package sources."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[2]


class RootfsError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise RootfsError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def regular(path):
    return path.is_file() and not path.is_symlink()


def safe_ancestors(rootfs, relative):
    current = rootfs
    for part in Path(relative).parts[:-1]:
        current /= part
        require(not current.is_symlink(), 'rootfs path has a symlinked parent: ' + relative)


def compare_bytes(expected, target, relative):
    require(regular(target), 'installed file missing or symlinked: ' + relative)
    require(target.read_bytes() == expected, 'installed bytes differ from authoritative source: ' + relative)
    return {'path': relative, 'sha256': digest(expected)}


def compare(source, target, relative):
    require(regular(source), 'source is not a regular package file: ' + str(source))
    return compare_bytes(source.read_bytes(), target, relative)


HISTORY_PATCH = 'patches/feeds/luci/applications/luci-app-wifihistory/120-dicttech-bounded-mld-history.patch'
HISTORY_FILES = {
    'usr/sbin/wifihistory': 'root/usr/sbin/wifihistory',
    'etc/init.d/wifihistory': 'root/etc/init.d/wifihistory',
    'usr/share/rpcd/ucode/wifihistory.uc': 'root/usr/share/rpcd/ucode/wifihistory.uc',
    'usr/share/rpcd/acl.d/luci-app-wifihistory.json': 'root/usr/share/rpcd/acl.d/luci-app-wifihistory.json',
}
FACTORY_PATCH = 'patches/feeds/app_airoha/luci-app-airoha-factory/120-dicttech-readonly-split-dsd.patch'
FACTORY_FILES = {
    'usr/libexec/rpcd/luci.airoha_factory': ('factory-status', 'luci-app-airoha-factory/root/usr/libexec/rpcd/luci.airoha_factory'),
    'www/luci-static/resources/view/airoha_factory/factory.js': ('factory-info-view', 'luci-app-airoha-factory/htdocs/luci-static/resources/view/airoha_factory/factory.js'),
}
FACTORY_TARGETS = {name: target for name, target in FACTORY_FILES.values()}
FACTORY_TARGETS['factory-translation'] = 'luci-app-airoha-factory/po/zh_Hans/luci-app-airoha-factory.po'
OVERVIEW_DIRECTORY = 'www/luci-static/resources/view/status/include'
WRTMESH_OVERVIEW = f'{OVERVIEW_DIRECTORY}/65_wrtmesh.js'
WIFI_OVERVIEW = f'{OVERVIEW_DIRECTORY}/60_wifi.js'
RETIRED_WRTMESH_PATHS = (
    'etc/config/xr_roaming', 'etc/config/xr_mesh', 'etc/init.d/xr_roaming',
    'usr/lib/xr-roaming', 'usr/share/rpcd/ucode/xrmesh.uc',
    'usr/share/rpcd/acl.d/xrmesh.json', 'usr/share/luci/menu.d/xrmesh.json',
    'www/luci-static/resources/xrmesh.js', 'www/luci-static/resources/xrmesh.css',
    'www/luci-static/resources/view/network/xrmesh.js',
)


def patch_postimage(patch, target):
    # These reviewed feed patches intentionally retain complete file context.
    # Auditing against their postimages also works before feeds are fetched.
    require(regular(patch), 'reviewed full-context feed patch missing or symlinked: ' + str(patch))
    lines = patch.read_text().splitlines(keepends=True)
    marker = '+++ b/' + target + '\n'
    require(lines.count(marker) == 1, 'reviewed patch target is missing or ambiguous: ' + target)
    start = lines.index(marker) + 1
    require(start < len(lines), 'reviewed feed patch has no postimage hunk: ' + target)
    match = re.fullmatch(r'@@ -1,\d+ \+1,(\d+) @@\n', lines[start])
    require(match is not None, 'reviewed feed patch lacks full file context: ' + target)
    result = []
    for line in lines[start + 1:]:
        if line.startswith('diff --git '):
            break
        require(not line.startswith('@@'), 'reviewed feed patch has incomplete postimage context: ' + target)
        if line.startswith((' ', '+')):
            result.append(line[1:])
    require(len(result) == int(match.group(1)), 'reviewed feed patch postimage length mismatch: ' + target)
    return ''.join(result).encode()


def history_sources(source_root):
    expected = {}
    patch = source_root / HISTORY_PATCH
    package = Path('applications/luci-app-wifihistory')
    feed = source_root / 'feeds/luci'
    for relative, suffix in HISTORY_FILES.items():
        target = str(package / suffix)
        expected[relative] = patch_postimage(patch, target)
        if feed.exists() or feed.is_symlink():
            current = feed / target
            require(regular(current) and current.read_bytes() == expected[relative],
                    'prepared feed differs from reviewed history patch: ' + target)
    return expected


def factory_policy(source_root):
    manifest = json.loads((source_root / 'configs/dicttech-ui-manifest.json').read_text())
    revision = manifest.get('feed_app_airoha_revision', '')
    require(re.fullmatch(r'[0-9a-f]{40}', revision) is not None, 'factory feed revision missing or malformed')
    config = (source_root / 'configs/dicttech-feeds.conf').read_text()
    pins = re.findall(r'^src-git app_airoha \S+\^([0-9a-f]{40})$', config, re.M)
    require(pins == [revision], 'factory UI manifest differs from locked app_airoha feed')
    rows = manifest.get('patches', {})
    for name, target in FACTORY_TARGETS.items():
        row = rows.get(name, {})
        require(row.get('patch') == FACTORY_PATCH and row.get('target') == target,
                'factory UI manifest target differs from reviewed patch: ' + name)
        for key in ('source_sha256', 'patched_sha256'):
            require(re.fullmatch(r'[0-9a-f]{64}', row.get(key, '')) is not None, 'factory UI manifest hash missing: ' + name)
    require(re.fullmatch(r'[0-9a-f]{64}', rows['factory-info-view'].get('minified_sha256', '')) is not None,
            'factory official minified hash missing')
    return manifest


def factory_sources(source_root):
    manifest = factory_policy(source_root)
    expected = {}
    postimages = {}
    for name, target in FACTORY_TARGETS.items():
        postimages[name] = patch_postimage(source_root / FACTORY_PATCH, target)
        require(digest(postimages[name]) == manifest['patches'][name]['patched_sha256'],
                'factory reviewed postimage differs from UI manifest: ' + name)
        feed = source_root / 'feeds/app_airoha'
        if feed.exists() or feed.is_symlink():
            current = feed / target
            require(regular(current) and current.read_bytes() == postimages[name],
                    'prepared feed differs from reviewed factory patch: ' + target)
    for relative, (name, _) in FACTORY_FILES.items():
        expected[relative] = postimages[name]
    return expected


def check_factory(rootfs, source_root, expected):
    manifest = factory_policy(source_root)
    rows = []
    for relative, data in expected.items():
        target = rootfs / relative
        safe_ancestors(rootfs, relative)
        if relative.startswith('usr/libexec/'):
            rows.append(compare_bytes(data, target, relative))
            mode = 0o755
        else:
            require(regular(target), 'factory view missing or symlinked: ' + relative)
            actual = digest(target.read_bytes())
            official = manifest['patches']['factory-info-view']['minified_sha256']
            # Both are complete byte identities. The normal full build also
            # recomputes the compact form with the locked LuCI host jsmin.
            require(actual in {digest(data), official}, 'factory view differs from reviewed source or official minified bytes')
            rows.append({'path': relative, 'sha256': actual,
                         'format': 'official-jsmin' if actual == official else 'reviewed-source'})
            mode = 0o644
        require(target.stat().st_mode & 0o7777 == mode, 'factory asset has unexpected mode: ' + relative)
        for parent in target.parents:
            if parent == rootfs:
                break
            require(not parent.stat().st_mode & 0o022, 'factory asset parent is group/other writable: ' + relative)
    return rows


def roaming_map(source_root):
    package = pinned_wrtmesh(source_root) / 'feed/wrtmesh'
    makefile = (package / 'Makefile').read_text()
    match = re.search(r'^define Package/wrtmesh/install\n(.*?)^endef$', makefile, re.M | re.S)
    require(match is not None, 'wrtmesh Makefile install block missing')
    translation = '$(INSTALL_DATA) $(PKG_BUILD_DIR)/wrtmesh.zh-cn.lmo $(1)/usr/lib/lua/luci/i18n/'
    require(sum(line.strip() == translation for line in match[1].splitlines()) == 1,
            'wrtmesh translation install mapping changed')
    mapping = {}
    for line in match[1].splitlines():
        if line.strip() == translation:
            continue
        words = line.split()
        if not words or words[0] not in {'$(INSTALL_BIN)', '$(INSTALL_DATA)', '$(INSTALL_CONF)'}:
            continue
        require(words[-1].startswith('$(1)/'), 'unsupported wrtmesh install destination')
        destination = words[-1][5:]
        for token in words[1:-1]:
            require(token.startswith('./files/'), 'unsupported wrtmesh install source')
            name = token[len('./files/'):]
            relative = destination + Path(name).name if destination.endswith('/') else destination
            require(relative not in mapping and '..' not in Path(relative).parts, 'duplicate or unsafe wrtmesh destination')
            mapping[relative] = package / 'files' / name
    require({p.name for p in mapping.values()} == {
        'helper.sh', 'common.jq', 'cli-report.jq', 'wrtmesh.init', 'wrtmesh.config',
        'wrtmesh_peers.config', 'mesh.uc', 'mesh-sample.uc', 'mesh-daemon.sh', 'wrtmesh.cgi',
        'wrtmesh.uc', 'wrtmesh-acl.json', 'wrtmesh-menu.json', 'wrtmesh.js', 'wrtmesh.css', 'wrtmesh-view.js',
        '65_wrtmesh.js', 'migrate-config.sh', 'readiness.uc',
    },
            'wrtmesh package mapping changed; review the rootfs checker')
    require(mapping.get(WRTMESH_OVERVIEW) == package / 'files/65_wrtmesh.js',
            'wrtmesh Overview module must install through the LuCI include directory')
    return mapping


def client_hints_map(source_root):
    files = source_root / 'package/dicttech/client-hints/files'
    return {
        'etc/config/client_hints': files / 'client_hints.config',
        'etc/init.d/client-hints': files / 'client-hints.init',
        'usr/share/ucode/client-hints/main.uc': files / 'main.uc',
        'usr/share/ucode/client-hints/hints.uc': files / 'hints.uc',
    }


def wisp_map(source_root):
    package = source_root / 'package/dicttech/wisp'
    # The station writer resolves credentials and the supplicant reports EAP
    # failures. A stale copy of either breaks the WISP interface contract.
    network = source_root / 'package/network'
    mapping = {
        'usr/share/ucode/wifi/supplicant.uc': network / 'config/wifi-scripts/files-ucode/usr/share/ucode/wifi/supplicant.uc',
        'usr/share/hostap/wpa_supplicant.uc': network / 'services/hostapd/files/wpa_supplicant.uc',
    }
    for subtree in ('files', 'luci'):
        directory = package / subtree
        for source in directory.rglob('*'):
            if source.is_file() or source.is_symlink():
                relative = str(source.relative_to(directory))
                require(relative not in mapping, 'duplicate WISP installation path')
                mapping[relative] = source
    require({'etc/config/wisp_local', 'etc/init.d/wisp', 'usr/libexec/wisp.uc', 'usr/libexec/wisp-probe',
             'usr/share/luci/menu.d/luci-app-wisp.json', 'usr/share/rpcd/acl.d/luci-app-wisp.json',
             'www/luci-static/resources/view/network/wisp.js',
             'www/luci-static/resources/view/network/wisp.css',
             *('usr/share/ucode/wisp/' + name + '.uc' for name in
               ('catalog', 'eap', 'link', 'policy', 'setup', 'scan'))} <= set(mapping),
            'incomplete WISP package source')
    return mapping


def maofan_map(source_root):
    packages = source_root / 'feeds/maofan/packages'
    theme = packages / 'luci-theme-maofan'
    app = packages / 'luci-app-maofan'
    mapping = {}
    for directory, prefix in ((theme / 'root', ''), (theme / 'htdocs', 'www/'),
                              (theme / 'ucode/template', 'usr/share/ucode/luci/template/'),
                              (app / 'root', ''), (app / 'htdocs', 'www/'),
                              (packages / 'maofan-data/root', '')):
        for source in directory.rglob('*'):
            if source.is_file() or source.is_symlink():
                relative = prefix + str(source.relative_to(directory))
                require(relative not in mapping, 'duplicate MaoFan installation path')
                mapping[relative] = source
    require({'etc/init.d/maofan-collector', 'etc/config/maofan', 'usr/libexec/rpcd/maofan',
             'etc/uci-defaults/30-luci-theme-maofan', 'usr/share/maofan/snapshot.uc',
             'usr/share/maofan/connection-counts.uc',
             'usr/share/luci/menu.d/zzz-luci-app-maofan.json', 'usr/share/rpcd/acl.d/luci-app-maofan.json',
             'usr/share/ucode/luci/template/themes/maofan/header.ut',
             'usr/share/ucode/luci/template/themes/maofan/sysauth.ut',
             'www/luci-static/maofan/theme.js', 'www/luci-static/resources/maofan/dashboard.js',
             'www/luci-static/resources/view/maofan/overview.js'} <= set(mapping),
            'incomplete MaoFan package source')
    return mapping


def check_themes(rootfs):
    for name, script in (('Maofan', '30-luci-theme-maofan'), ('Glass', '30_luci-theme-glass')):
        relative = 'etc/uci-defaults/' + script
        safe_ancestors(rootfs, relative)
        require(regular(rootfs / relative), 'missing theme registration: ' + relative)
        contents = (rootfs / relative).read_text()
        require('mediaurlbase' not in contents, 'theme registration must preserve user choice: ' + relative)
        require(f'luci.themes.{name}=/luci-static/{name.lower()}' in contents,
                'theme missing from the selector: ' + name)
        header = f'usr/share/ucode/luci/template/themes/{name.lower()}/header.ut'
        safe_ancestors(rootfs, header)
        require(regular(rootfs / header), 'missing native theme header: ' + name)
    stun = 'usr/libexec/maofan-stun'
    safe_ancestors(rootfs, stun)
    require(regular(rootfs / stun) and os.access(rootfs / stun, os.X_OK), 'MaoFan STUN helper missing')
    for relative in ('usr/libexec/maofan-upgrade.sh', 'usr/share/maofan/upgrade.uc',
                     'usr/share/maofan/static_ip.uc', 'usr/share/maofan/wallpapers.uc'):
        safe_ancestors(rootfs, relative)
        require(not os.path.lexists(rootfs / relative), 'obsolete MaoFan component: ' + relative)


def compiled_translation(source_root, name):
    compiler = source_root / 'staging_dir/hostpkg/bin/po2lmo'
    if name == 'wrtmesh':
        package = pinned_wrtmesh(source_root) / 'feed/wrtmesh'
    elif name == 'maofan':
        package = source_root / 'feeds/maofan/packages/luci-app-maofan'
    else:
        package = source_root / 'package/dicttech' / name
    source = package / 'po/zh_Hans' / f'{name}.po'
    require(regular(compiler) and os.access(compiler, os.X_OK), f'{name} translation compiler missing')
    require(regular(source), f'{name} translation source missing')
    with tempfile.TemporaryDirectory(prefix=f'{name}-translation-') as directory:
        output = Path(directory) / f'{name}.zh-cn.lmo'
        result = subprocess.run([str(compiler), str(source), str(output)],
                                capture_output=True, timeout=10)
        require(result.returncode == 0 and regular(output), f'{name} translation compilation failed')
        return output.read_bytes()


GENERATOR_FILES = {
    'usr/share/ucode/wifi/supplicant.uc': 'package/network/config/wifi-scripts/files-ucode/usr/share/ucode/wifi/supplicant.uc',
    'etc/board.d/02_network': 'target/linux/airoha/an7581/base-files/etc/board.d/02_network',
    'lib/preinit/81_xr1710g_network_role': 'package/dicttech/xr1710g-full/files/81_xr1710g_network_role',
    'etc/uci-defaults/95-dicttech-theme': 'package/dicttech/xr1710g-full/files/95-dicttech-theme',
    'etc/uci-defaults/99-xr1710g-network-role': 'package/dicttech/xr1710g-full/files/99-xr1710g-network-role',
    'lib/wifi/mac80211.uc': 'package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc',
    'etc/board.d/03_wifi_defaults': 'package/network/config/airoha-an7581-mt7996-board/files/etc/board.d/03_wifi_defaults',
    'etc/uci-defaults/03_wireless': 'package/network/config/airoha-an7581-mt7996-board/files/etc/uci-defaults/03_wireless',
    'etc/uci-defaults/50-root-passwd': 'package/base-files/files/etc/uci-defaults/50-root-passwd',
    'etc/uci-defaults/50-dropbear': 'package/network/services/dropbear/files/dropbear.defaults',
}


def check_generators(source_root, rootfs):
    rows = []
    for relative, source in GENERATOR_FILES.items():
        rows.append(compare(source_root / source, rootfs / relative, relative))
        content = (rootfs / relative).read_text()
        require('/usr/share/dicttech-ap/' not in content and '/usr/share/dicttech-setup/' not in content,
                'personal factory suppression remains in generator: ' + relative)
    for relative in ('lib/wifi/mac80211.uc', 'etc/board.d/03_wifi_defaults', 'etc/uci-defaults/03_wireless'):
        require('/etc/xr1710g-full' in (rootfs / relative).read_text(), 'full-edition wireless guard missing: ' + relative)
    return rows


def cli_map(source_root):
    directory = source_root / 'package/dicttech/xr1710g-cli/files'
    mapping = {str(p.relative_to(directory)): p for p in directory.rglob('*') if p.is_file()}
    require(len(mapping) == 11 and 'etc/profile.d/80-xr1710g-cli.sh' in mapping,
            'unexpected Full CLI package layout')
    for relative, path in mapping.items():
        require(regular(path) and path.stat().st_mode & 0o7777 == 0o644,
                'invalid CLI source mode: ' + relative)
        require('authorized_keys' not in relative and 'ssh-ed25519 ' not in path.read_text()
                and 'ssh-rsa ' not in path.read_text() and 'PRIVATE KEY-----' not in path.read_text(),
                'authentication material in Full CLI assets')
    return mapping



def preset_sections(path):
    """Read only UCI data; reject malformed or ambiguous preset declarations."""
    if not path.exists() and not path.is_symlink():
        return []
    require(regular(path), 'preset UCI config is not regular: ' + path.name)
    current, sections = None, []
    for line in path.read_text().splitlines():
        words = shlex.split(line, comments=True)
        if not words:
            continue
        if words[0] == 'config':
            require(len(words) in (2, 3), 'invalid preset UCI section')
            current = {'type': words[1], 'options': {}}; sections.append(current)
        else:
            require(words[0] in ('option', 'list') and current is not None and len(words) == 3,
                    'invalid preset UCI option')
            key, value = words[1:]
            options = current['options']
            if words[0] == 'list':
                require(key not in options or isinstance(options[key], list), 'ambiguous preset UCI option')
                options.setdefault(key, []).append(value)
            else:
                require(key not in options, 'duplicate preset UCI option')
                options[key] = value
    return sections

def check_unprovisioned(rootfs, source_root, role=None):
    marker = rootfs / 'etc/xr1710g-full'
    require(regular(marker) and marker.stat().st_mode & 0o7777 == 0o644 and marker.read_bytes()==b'XR1710G Full\n', 'invalid full-edition marker')
    role_file = rootfs / 'etc/xr1710g-network-role'
    require(regular(role_file) and role_file.stat().st_mode & 0o7777 == 0o644,
            'network role marker missing or unsafe')
    actual_role = role_file.read_text().strip()
    require(actual_role in ('gateway', 'ap') and (role is None or actual_role == role),
            'network role marker differs from selected role')
    # Full ships the original accelerator for opt-in use. Client-side MAC
    # translation is a separate upstream feature and does not implement WISP.
    mat = rootfs / 'lib/bpf/bridger-mat-bpf.o'
    require(not mat.exists() and not mat.is_symlink(), 'unexpected bridger client MAC translation')
    require(regular(rootfs / 'lib/bpf/bridger-bpf.o'), 'bridger BPF program missing')
    bridger = rootfs / 'etc/config/bridger'
    require(regular(bridger) and
            re.findall(r"^\s*option\s+enabled\s+(\S+)", bridger.read_text(), re.M) == ["'0'"],
            'bridger must remain opt-in')
    directory = rootfs / 'etc/wrtix'
    require(directory.is_dir() and not directory.is_symlink() and directory.stat().st_mode & 0o777 == 0o700,
            'private deployment directory must be regular 0700')
    require(not list(directory.iterdir()), 'virgin rootfs contains deployment state or secrets')
    require(not preset_sections(rootfs / 'etc/config/wisp_local'),
            'virgin rootfs contains local wireless uplinks')
    forbidden = ('etc/config/wisp', 'etc/dicttech-ap', 'etc/dicttech-setup', 'etc/dicttech-ap-bootstrap-key',
                 'usr/share/dicttech-ap', 'usr/share/dicttech-setup', 'usr/share/dicttech-cli',
                 'usr/libexec/dicttech-setup', 'usr/libexec/dicttech-cli',
                 'root/.zshrc', 'root/.vimrc', 'root/.tmux.conf', 'etc/wrtmesh/migration')
    for relative in forbidden:
        path = rootfs / relative
        require(not path.exists() and not path.is_symlink(), 'personal asset remains in full image: ' + relative)
    for pattern in ('etc/dropbear/dropbear_*_host_key', 'etc/ssh/ssh_host_*_key', 'etc/uhttpd.key'):
        require(not list(rootfs.glob(pattern)), 'virgin rootfs contains a private device key')
    for relative in ('etc/dropbear/authorized_keys', 'root/.ssh/authorized_keys', 'root/.ssh/authorized_keys2'):
        path = rootfs / relative
        require(not path.is_symlink() and (not path.exists() or regular(path) and not path.read_bytes().strip()),
                'virgin full image contains preset authorized SSH keys')
    shadow = rootfs / 'etc/shadow'
    require(regular(shadow) and shadow.stat().st_mode & 0o777 == 0o600, 'virgin rootfs shadow must be regular 0600')
    rows = [line.split(':') for line in shadow.read_text().splitlines() if line.startswith('root:')]
    require(len(rows)==1 and len(rows[0])==9 and rows[0][1] in {'', '!', '*'}, 'virgin rootfs contains a preset root password')
    passwd = rootfs / 'etc/passwd'
    require(regular(passwd), 'virgin rootfs passwd missing or symlinked')
    rows = [line.split(':') for line in passwd.read_text().splitlines() if line.startswith('root:')]
    require(len(rows)==1 and len(rows[0])==7 and rows[0][-1]=='/bin/ash', 'full image overrides the default root shell')
    # Board detection creates network configuration on first boot. A virgin
    # image must not carry site-specific interfaces under any chosen name.
    require(not preset_sections(rootfs / 'etc/config/network'),
            'virgin rootfs contains preset network sections')
    # acme-common treats a cert section without an enabled option as enabled.
    for section in preset_sections(rootfs / 'etc/config/acme'):
        if section['type'] == 'cert':
            require(section['options'].get('enabled') == '0', 'virgin rootfs enables ACME issuance')
    for section in preset_sections(rootfs / 'etc/config/wireless'):
        require(section['type'] in ('wifi-iface', 'wifi-device'), 'invalid preset wireless section type')
        options = section['options']
        require(options.get('disabled') == '1', 'virgin rootfs has enabled preset Wi-Fi')
        require(not any(options.get(key) for key in ('key', 'key1', 'key2', 'key3', 'key4',
                    'sae_password', 'wpa_psk', 'r0kh', 'r1kh')),
                'virgin rootfs contains preset Wi-Fi credentials')
        require(not any(options.get(key) for key in ('ssid', 'bssid', 'macaddr', 'macaddr_base', 'mld_addr', 'nasid')),
                'virgin rootfs contains preset wireless identity')
    for section in preset_sections(rootfs / 'etc/config/firewall'):
        require(section['type'] in ('defaults', 'zone', 'forwarding', 'rule'),
                'virgin rootfs contains nondefault firewall section')
        options = section['options']
        for key, value in options.items():
            values = value if isinstance(value, list) else [value]
            if key == 'network':
                require(all(v in ('lan', 'wan', 'wan6') for v in values),
                        'virgin rootfs contains site-specific firewall network')
            elif key in ('src', 'dest'):
                require(all(v in ('lan', 'wan', '*') for v in values),
                        'virgin rootfs contains site-specific firewall zone')
            elif key in ('src_ip', 'dest_ip', 'src_mac', 'dest_mac'):
                # The standard MLD and DHCPv6 reply filters use an IPv6 link-local prefix.
                mld_source = key == 'src_ip' and values == ['fe80::/10']
                dhcpv6_destination = key == 'dest_ip' and section['type'] == 'rule' and options == {
                    'name': 'Allow-DHCPv6', 'src': 'wan', 'proto': 'udp', 'dest_ip': 'fe80::/10',
                    'dest_port': '546', 'family': 'ipv6', 'target': 'ACCEPT',
                }
                require(mld_source or dhcpv6_destination,
                        'virgin rootfs contains site-specific firewall address')
        if section['type'] == 'zone':
            require(section['options'].get('name') in ('lan', 'wan'),
                    'virgin rootfs contains site-specific firewall zone')
    for name in ('wrtmesh', 'wrtmesh_peers'):
        config = rootfs / 'etc/config' / name
        require(regular(config), name + ' configuration missing')
        require(all(not line.strip() or line.lstrip().startswith("#") for line in config.read_text().splitlines()),
                name + ' must ship without predefined profiles or peers')
    for relative in RETIRED_WRTMESH_PATHS:
        path = rootfs / relative
        require(not path.exists() and not path.is_symlink(), 'retired wrtmesh path remains in rootfs: ' + relative)
    for relative in ('etc/config/cpufreq', 'etc/init.d/cpufreq',
                     'etc/uci-defaults/10-cpufreq', 'etc/uci-defaults/11-xr1710g-cpufreq-defaults'):
        path = rootfs / relative
        require(not path.exists() and not path.is_symlink(),
                'unsupported AN7581 cpufreq boot input remains in rootfs: ' + relative)
    require(not list(rootfs.glob('etc/rc.d/*cpufreq')),
            'unsupported AN7581 cpufreq startup link remains in rootfs')
    for relative, target in {
        'www/wrtmesh': '/tmp/wrtmesh-public',
        'www/xr-roaming': '/tmp/wrtmesh-public',
        'www/cgi-bin/xr-mesh': 'wrtmesh',
    }.items():
        path = rootfs / relative
        safe_ancestors(rootfs, relative)
        require(path.is_symlink() and os.readlink(path) == target,
                'wrtmesh publication or compatibility link has unexpected target: ' + relative)
    return {'network_role':actual_role, 'deployment_state':'absent', 'private_host_identity':'absent', 'preset_root_password':False,
            'preset_authorized_keys':'absent', 'root_shell':'/bin/ash', 'roaming_default':'unconfigured',
            'cpufreq_boot_inputs':'absent'}


def manifest_policy(source_root, path):
    spec = importlib.util.spec_from_file_location('dicttech_check_build_policy', source_root / 'scripts/dicttech/check-build.py')
    require(spec is not None and spec.loader is not None, 'build policy module missing')
    policy = importlib.util.module_from_spec(spec); spec.loader.exec_module(policy)
    packages = set()
    for line in path.read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9+_.-]* - .+', line) is not None, 'invalid installed-package manifest row')
        name = line.split(' - ', 1)[0]
        require(name not in packages, 'duplicate installed-package manifest row')
        packages.add(name)
    missing = sorted(policy.REQUIRED - packages); forbidden = sorted(policy.FORBIDDEN & packages)
    require(not missing and not forbidden, 'actual package policy mismatch: ' + json.dumps({'missing': missing, 'forbidden': forbidden}))
    return {'manifest_sha256': digest(path.read_bytes()), 'package_count': len(packages), 'required': sorted(policy.REQUIRED), 'forbidden_present': []}


RPC_CODE_ROOTS = ('usr/share/rpcd/ucode', 'usr/lib/rpcd', 'usr/libexec/rpcd',
                  'usr/share/ucode/luci', 'usr/lib/ucode/luci')
RPC_REQUIRED_FILES = ('usr/share/rpcd/ucode/luci', 'usr/lib/rpcd/ucode.so',
                      'usr/lib/rpcd/rrdns.so', 'usr/lib/ucode/resolv.so', 'usr/lib/ucode/netaddr.so',
                      'usr/lib/rpcd/luci.so', 'usr/libexec/rpcd/luci.airoha_npu',
                      'usr/libexec/rpcd/luci.fan', 'usr/lib/ucode/luci/core.so',
                      'usr/share/ucode/luci/sys.uc', 'usr/share/ucode/luci/version.uc',
                      'usr/share/ucode/luci/zoneinfo.uc')


def check_luci_rpc(rootfs):
    # rpcd deliberately refuses world-writable ucode plugins. The source cache's
    # host permissions are not authoritative: inspect the installed code and
    # its parents after package assembly/extraction, including imported modules.
    checked = set()
    for relative in RPC_CODE_ROOTS:
        directory = rootfs / relative
        safe_ancestors(rootfs, relative)
        require(directory.is_dir() and not directory.is_symlink(), 'RPC code directory is missing or symlinked: ' + relative)
        for path in [directory, *directory.parents]:
            if path == rootfs:
                break
            checked.add(path)
        for path in directory.rglob('*'):
            require(not path.is_symlink() and (path.is_dir() or path.is_file()),
                    'RPC code path is not a regular file/directory: ' + str(path.relative_to(rootfs)))
            checked.add(path)
    for relative in RPC_REQUIRED_FILES:
        path = rootfs / relative
        require(regular(path) and path.stat().st_size > 0, 'required LuCI RPC file is missing or empty: ' + relative)
    for path in sorted(checked):
        require(not path.stat().st_mode & 0o022, 'RPC code or parent is group/other writable: ' + str(path.relative_to(rootfs)))
    return {'required_files': list(RPC_REQUIRED_FILES), 'code_and_parent_paths_checked': len(checked),
            'group_or_other_writable': False}


def pinned_feed(name, source_root):
    spec = importlib.util.spec_from_file_location('dicttech_build_policy', source_root / 'scripts/dicttech/check-build.py')
    policy = importlib.util.module_from_spec(spec); spec.loader.exec_module(policy)
    return policy.local_feed_source(name, source_root)[0]


def pinned_wrtix(source_root):
    return pinned_feed('wrtix', source_root)


def pinned_wrtmesh(source_root):
    return pinned_feed('wrtmesh', source_root)


def profile_map(source_root):
    marker_package = source_root / 'package/dicttech/xr1710g-full/Makefile'
    require(regular(marker_package), 'public full-edition marker package missing')
    require("printf 'XR1710G Full\\n' > $(1)/etc/xr1710g-full" in marker_package.read_text(), 'full marker install recipe changed')
    mapping = {}
    wrtix = pinned_wrtix(source_root)
    mapping.update({
        'usr/libexec/wrtix/agent': wrtix / 'agent/agent.sh',
        'etc/init.d/wrtix-agent': wrtix / 'agent/guard.init',
        'usr/share/wrtix/contract.json': wrtix / 'agent/contract.json',
    })
    assets = wrtix / 'feed/wrtix-agent/files'
    mapping.update({str(path.relative_to(assets)): path for path in assets.rglob('*') if path.is_file() or path.is_symlink()})
    return mapping


def check_runtime_manifest(rootfs):
    files = ('usr/libexec/wrtix/agent', 'etc/init.d/wrtix-agent', 'usr/share/wrtix/contract.json')
    for relative in ('usr/libexec/dicttech-ap', 'usr/lib/dicttech-ap', 'etc/init.d/dicttech-ap-guard'):
        require(not (rootfs / relative).exists() and not (rootfs / relative).is_symlink(), 'retired runtime remains in rootfs: ' + relative)
    for relative in (*files, 'usr/libexec/wrtix/package-lifecycle', 'lib/apk/commit_hooks.d/50-wrtix', 'lib/upgrade/wrtix.sh'):
        path = rootfs / relative
        expected = 0o644 if relative in ('usr/share/wrtix/contract.json', 'lib/upgrade/wrtix.sh') else 0o755
        require(path.stat().st_mode & 0o7777 == expected, 'wrtix runtime has unexpected mode: ' + relative)
        for parent in path.parents:
            if parent == rootfs:
                break
            require(not parent.stat().st_mode & 0o022, 'wrtix runtime parent is group/other writable: ' + relative)
    expected = ''.join(digest((rootfs / name).read_bytes()) + '  ' + name + '\n' for name in files).encode()
    return compare_bytes(expected, rootfs / 'usr/share/wrtix/runtime.sha256', 'usr/share/wrtix/runtime.sha256')


def check_rootfs(rootfs, source_root=REPO, manifest=None, role=None):
    rootfs, source_root = rootfs.resolve(), source_root.resolve()
    require(rootfs.is_dir(), 'rootfs directory missing')
    for relative in ('etc/wrtix/managed.json', 'etc/dropbear/key', 'etc/ssh/key', 'www/wrtmesh', 'lib/wifi/mac80211.uc'):
        safe_ancestors(rootfs, relative)
    mapping = profile_map(source_root)
    mapping['etc/sysctl.d/12-tcp-bbr.conf'] = source_root / 'package/kernel/linux/files/sysctl-tcp-bbr.conf'
    mapping.update(roaming_map(source_root))
    services = {'WISP': wisp_map(source_root), 'client-hints': client_hints_map(source_root)}
    for files in services.values():
        mapping.update(files)
    mapping.update(maofan_map(source_root))
    cli = cli_map(source_root)
    mapping.update(cli)
    history = history_sources(source_root)
    factory = factory_sources(source_root)
    for relative in {**mapping, **GENERATOR_FILES, **history, **factory}:
        safe_ancestors(rootfs, relative)
    rows = [compare(path, rootfs / relative, relative) for relative, path in sorted(mapping.items())]
    require((rootfs / WRTMESH_OVERVIEW).stat().st_mode & 0o7777 == 0o644,
            'wrtmesh Overview module has unexpected mode')
    safe_ancestors(rootfs, WIFI_OVERVIEW)
    wifi = rootfs / WIFI_OVERVIEW
    require(regular(wifi) and wifi.stat().st_size > 0, 'LuCI Wi-Fi Overview module missing or empty')
    require(not re.search(rb'''["'](?:xrmesh|wrtmesh)["']''', wifi.read_bytes()),
            'legacy wrtmesh integration remains in the LuCI Wi-Fi Overview module')
    check_themes(rootfs)
    for name in ('wrtmesh', 'wisp', 'maofan'):
        translation = f'usr/lib/lua/luci/i18n/{name}.zh-cn.lmo'
        safe_ancestors(rootfs, translation)
        rows.append(compare_bytes(compiled_translation(source_root, name), rootfs / translation, translation))
        require((rootfs / translation).stat().st_mode & 0o7777 == 0o644,
                f'{name} translation has unexpected mode')
    for name, files in services.items():
        for relative in files:
            mode = 0o755 if relative.startswith(('etc/init.d/', 'usr/libexec/')) else (
                0o600 if relative.startswith('etc/config/') else 0o644)
            require((rootfs / relative).stat().st_mode & 0o7777 == mode,
                    f'invalid installed {name} file mode: {relative}')
    for relative in cli:
        require((rootfs / relative).stat().st_mode & 0o7777 == 0o644,
                'invalid installed CLI file mode: ' + relative)
    rows.append(check_runtime_manifest(rootfs))
    rows += check_generators(source_root, rootfs)
    rows += [compare_bytes(expected, rootfs / relative, relative) for relative, expected in sorted(history.items())]
    rows += check_factory(rootfs, source_root, factory)
    result = {'schema_version': 1, 'passed': True, 'files_checked': rows,
              'clean_image': check_unprovisioned(rootfs, source_root, role), 'luci_rpc': check_luci_rpc(rootfs),
              'scope': 'virgin assembled or extracted rootfs; not a running/provisioned AP'}
    if manifest:
        result['packages'] = manifest_policy(source_root, manifest)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--role', choices=('gateway', 'ap'))
    parser.add_argument('--rootfs', required=True, type=Path)
    parser.add_argument('--source-root', default=REPO, type=Path, help='authoritative reviewed source tree, not an unverified build mirror')
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output:
        require(not args.output.resolve().is_relative_to(args.rootfs.resolve()), 'report output must be outside the verified rootfs')
        require(args.manifest is None or args.output.resolve() != args.manifest.resolve(), 'report output must not overwrite the package manifest')
    result = check_rootfs(args.rootfs, args.source_root, args.manifest, args.role)
    text = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    try:
        main()
    except (RootfsError, OSError, UnicodeError, ValueError, ImportError, subprocess.SubprocessError) as exc:
        print('Rootfs check failed: ' + str(exc), file=sys.stderr)
        raise SystemExit(1)
