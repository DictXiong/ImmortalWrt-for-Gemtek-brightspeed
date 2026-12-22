#!/usr/bin/env python3
"""No-device tests for source/installed byte identity and virgin-image policy."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'check-rootfs.py'
spec = importlib.util.spec_from_file_location('check_ap_rootfs', SOURCE)
check = importlib.util.module_from_spec(spec); spec.loader.exec_module(check)


class RootfsChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='dicttech-rootfs-fixture-')
        self.root = Path(self.temp.name) / 'rootfs'; self.root.mkdir()
        wrtix = Path(self.temp.name) / 'wrtix'
        for relative in ('agent/agent.sh', 'agent/guard.init', 'agent/contract.json',
                         'feed/wrtix-agent/files/usr/libexec/wrtix/package-lifecycle',
                         'feed/wrtix-agent/files/lib/apk/commit_hooks.d/50-wrtix',
                         'feed/wrtix-agent/files/lib/upgrade/wrtix.sh'):
            path = wrtix / relative; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('# synthetic immutable package asset\n')
        self.wrtix_patch = patch.object(check, 'pinned_wrtix', return_value=wrtix)
        self.wrtix_patch.start(); self.addCleanup(self.wrtix_patch.stop)
        for relative, source in check.profile_map(check.REPO).items():
            target = self.root / relative; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            if relative.startswith(('etc/init.d/', 'usr/libexec/', 'lib/apk/commit_hooks.d/')):
                target.chmod(0o755)
        bpf = self.root / 'lib/bpf'
        bpf.mkdir(parents=True, exist_ok=True)
        (bpf / 'bridger-bpf.o').write_bytes(b'fixture')
        (self.root / 'etc/config').mkdir(parents=True, exist_ok=True)
        (self.root / 'etc/config/bridger').write_text("config defaults\n\toption enabled '0'\n")
        wrtmesh = Path(os.environ.get('WRTMESH_SOURCE', check.REPO.parent / 'wrtmesh')).resolve()
        patcher = patch.object(check, 'pinned_wrtmesh', return_value=wrtmesh)
        patcher.start()
        self.addCleanup(patcher.stop)
        for relative, source in check.roaming_map(check.REPO).items():
            target = self.root / relative; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        (self.root / check.WIFI_OVERVIEW).write_text('/* Native LuCI Wi-Fi Overview fixture */\n')
        translation = b'synthetic immutable compiled translation\n'
        patcher = patch.object(check, 'compiled_translation', return_value=translation)
        patcher.start()
        self.addCleanup(patcher.stop)
        packages = Path(self.temp.name) / 'feeds/maofan/packages'
        for package, files in {
            'luci-theme-maofan': ['root/etc/uci-defaults/30-luci-theme-maofan',
                                  'htdocs/luci-static/maofan/theme.js',
                                  'ucode/template/themes/maofan/header.ut',
                                  'ucode/template/themes/maofan/sysauth.ut'],
            'luci-app-maofan': ['root/usr/share/luci/menu.d/zzz-luci-app-maofan.json',
                                'root/usr/share/rpcd/acl.d/luci-app-maofan.json',
                                'htdocs/luci-static/resources/maofan/dashboard.js',
                                'htdocs/luci-static/resources/view/maofan/overview.js'],
            'maofan-data': ['root/etc/init.d/maofan-collector', 'root/etc/config/maofan',
                            'root/usr/libexec/rpcd/maofan', 'root/usr/share/maofan/snapshot.uc',
                            'root/usr/share/maofan/connection-counts.uc'],
        }.items():
            for filename in files:
                source = packages / package / filename
                source.parent.mkdir(parents=True, exist_ok=True)
                if filename.endswith('/30-luci-theme-maofan'):
                    source.write_text('uci set luci.themes.Maofan=/luci-static/maofan\n')
                else:
                    source.write_text('synthetic theme asset\n')
        mapping = check.maofan_map(Path(self.temp.name))
        patcher = patch.object(check, 'maofan_map', return_value=mapping)
        patcher.start()
        self.addCleanup(patcher.stop)
        for relative, source in mapping.items():
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        (self.root / 'etc/uci-defaults/30_luci-theme-glass').write_text(
            'uci set luci.themes.Glass=/luci-static/glass\n')
        glass = self.root / 'usr/share/ucode/luci/template/themes/glass'
        glass.mkdir(parents=True, exist_ok=True)
        (glass / 'header.ut').write_text('synthetic Glass header\n')
        stun = self.root / 'usr/libexec/maofan-stun'
        stun.touch()
        stun.chmod(0o755)
        for name in ('wrtmesh', 'wisp', 'maofan'):
            target = self.root / f'usr/lib/lua/luci/i18n/{name}.zh-cn.lmo'
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(translation)
            target.chmod(0o644)
        for relative, source in {**check.wisp_map(check.REPO), **check.client_hints_map(check.REPO)}.items():
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            if relative.startswith('etc/config/'):
                target.chmod(0o600)
        for relative, source in check.cli_map(check.REPO).items():
            target = self.root / relative; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        for relative, source in check.GENERATOR_FILES.items():
            target = self.root / relative; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(check.REPO / source, target)
        bbr = self.root / 'etc/sysctl.d/12-tcp-bbr.conf'
        bbr.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(check.REPO / 'package/kernel/linux/files/sysctl-tcp-bbr.conf', bbr)
        (self.root / 'etc/wrtix').mkdir(mode=0o700)
        (self.root / 'etc/xr1710g-full').write_text('XR1710G Full\n')
        (self.root / 'etc/xr1710g-network-role').write_text('gateway\n')
        files = ('usr/libexec/wrtix/agent', 'etc/init.d/wrtix-agent', 'usr/share/wrtix/contract.json')
        (self.root / 'usr/share/wrtix/runtime.sha256').write_text(''.join(check.digest((self.root / name).read_bytes()) + '  ' + name + '\n' for name in files))
        shadow = self.root / 'etc/shadow'; shadow.write_text('root:::0:99999:7:::\nservice:*:0:0:99999:7:::\n'); shadow.chmod(0o600)
        (self.root / 'www/wrtmesh').symlink_to('/tmp/wrtmesh-public')
        (self.root / 'www/xr-roaming').symlink_to('/tmp/wrtmesh-public')
        (self.root / 'www/cgi-bin/xr-mesh').symlink_to('wrtmesh')
        (self.root / 'etc/resolv.conf').symlink_to('/tmp/resolv.conf')
        (self.root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/ash\n')
        for relative in check.RPC_REQUIRED_FILES:
            target = self.root / relative; target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('public synthetic RPC fixture\n'); target.chmod(0o644)
        for relative, content in check.history_sources(check.REPO).items():
            target = self.root / relative; target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content); target.chmod(0o755 if relative in ('usr/sbin/wifihistory', 'etc/init.d/wifihistory') else 0o644)
        for relative, content in check.factory_sources(check.REPO).items():
            target = self.root / relative; target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content); target.chmod(0o755 if relative.startswith('usr/libexec/') else 0o644)

    def tearDown(self):
        self.temp.cleanup()

    def test_selected_network_role_must_match(self):
        self.assertEqual(check.check_rootfs(self.root, role='gateway')['clean_image']['network_role'], 'gateway')
        with self.assertRaisesRegex(check.RootfsError, 'network role marker differs'):
            check.check_rootfs(self.root, role='ap')
        (self.root / 'etc/xr1710g-network-role').write_text('ap\n')
        self.assertEqual(check.check_rootfs(self.root, role='ap')['clean_image']['network_role'], 'ap')

    def test_cli_installed_identity_and_permissions(self):
        target = self.root / 'etc/profile.d/80-xr1710g-cli.sh'
        target.chmod(0o666)
        with self.assertRaisesRegex(check.RootfsError, 'CLI file mode'):
            check.check_rootfs(self.root)
        target.chmod(0o644)
        target.write_text('exec /bin/false\n')
        with self.assertRaisesRegex(check.RootfsError, 'installed bytes differ'):
            check.check_rootfs(self.root)

    def test_matching_public_package_files_and_safe_defaults_pass(self):
        report = check.check_rootfs(self.root)
        self.assertTrue(report['passed'])
        self.assertGreaterEqual(len(report['files_checked']), 20)
        self.assertFalse(report['clean_image']['preset_root_password'])
        self.assertEqual(report['clean_image']['preset_authorized_keys'], 'absent')

    def test_theme_registration_must_not_override_settings(self):
        (self.root / 'etc/uci-defaults/30_luci-theme-glass').write_text(
            'uci set luci.main.mediaurlbase=/luci-static/glass\n')
        with self.assertRaisesRegex(check.RootfsError, 'preserve user choice'):
            check.check_rootfs(self.root)

    def test_secondary_theme_remains_selectable_and_renderable(self):
        (self.root / 'usr/share/ucode/luci/template/themes/glass/header.ut').unlink()
        with self.assertRaisesRegex(check.RootfsError, 'missing native theme header'):
            check.check_rootfs(self.root)
        (self.root / 'etc/uci-defaults/30_luci-theme-glass').write_text('exit 0')
        with self.assertRaisesRegex(check.RootfsError, 'theme missing from the selector'):
            check.check_rootfs(self.root)

    def test_legacy_theme_updater_is_rejected(self):
        (self.root / 'usr/libexec/maofan-upgrade.sh').touch()
        with self.assertRaisesRegex(check.RootfsError, 'obsolete MaoFan component'):
            check.check_rootfs(self.root)

    def test_client_hints_config_is_private(self):
        (self.root / 'etc/config/client_hints').chmod(0o644)
        with self.assertRaisesRegex(check.RootfsError, 'client-hints file mode'):
            check.check_rootfs(self.root)

    def test_wisp_private_state_and_defaults(self):
        local = self.root / 'etc/config/wisp_local'
        local.chmod(0o644)
        with self.assertRaisesRegex(check.RootfsError, 'WISP file mode'):
            check.check_rootfs(self.root)
        local.chmod(0o600)
        (self.root / 'etc/config/wisp').write_text("config wisp 'main'\n")
        with self.assertRaisesRegex(check.RootfsError, 'personal asset'):
            check.check_rootfs(self.root)

    def test_uplink_and_mesh_assets_require_exact_bytes(self):
        for relative in ('usr/lib/lua/luci/i18n/maofan.zh-cn.lmo',
                         'www/luci-static/resources/view/maofan/overview.js',
                         'usr/share/ucode/luci/template/themes/maofan/header.ut',
                         'etc/uci-defaults/95-dicttech-theme',
                         'usr/lib/lua/luci/i18n/wrtmesh.zh-cn.lmo',
                         'usr/lib/lua/luci/i18n/wisp.zh-cn.lmo',
                         'usr/share/ucode/client-hints/hints.uc',
                         'usr/share/ucode/client-hints/main.uc',
                         'etc/init.d/client-hints',
                         'usr/share/ucode/wisp/catalog.uc',
                         'usr/share/ucode/wisp/eap.uc',
                         'usr/share/ucode/wifi/supplicant.uc',
                         'usr/share/hostap/wpa_supplicant.uc',
                         'www/luci-static/resources/view/network/wisp.js',
                         'www/luci-static/resources/wrtmesh.css', check.WRTMESH_OVERVIEW):
            with self.subTest(relative=relative):
                path = self.root / relative
                original = path.read_bytes()
                path.write_bytes(b'tampered\n')
                with self.assertRaisesRegex(check.RootfsError, 'authoritative source'):
                    check.check_rootfs(self.root)
                path.unlink()
                with self.assertRaisesRegex(check.RootfsError, 'missing or symlinked'):
                    check.check_rootfs(self.root)
                path.write_bytes(original)
                path.chmod(0o644)

    def test_old_wrtmesh_patch_in_native_luci_wifi_module_rejected(self):
        native = self.root / check.WIFI_OVERVIEW
        for module in ('xrmesh', 'wrtmesh'):
            with self.subTest(module=module):
                native.write_text(f"return L.require('{module}').then(mesh => mesh.status());\n")
                with self.assertRaisesRegex(check.RootfsError, 'legacy wrtmesh integration'):
                    check.check_rootfs(self.root)

    def test_retired_wrtmesh_runtime_and_migration_backups_are_not_image_inputs(self):
        for relative in (*check.RETIRED_WRTMESH_PATHS, 'etc/wrtmesh/migration/roaming.uci'):
            with self.subTest(relative=relative):
                path = self.root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('retired or private fixture\n')
                with self.assertRaises(check.RootfsError):
                    check.check_rootfs(self.root)
                path.unlink()
                if relative.endswith('migration/roaming.uci'):
                    path.parent.rmdir()

    def test_wrtmesh_wire_compatibility_links_have_exact_targets(self):
        for relative in ('www/wrtmesh', 'www/xr-roaming', 'www/cgi-bin/xr-mesh'):
            with self.subTest(relative=relative):
                path = self.root / relative
                target = path.readlink()
                path.unlink()
                path.symlink_to('/tmp/wrong-fixture')
                with self.assertRaisesRegex(check.RootfsError, 'compatibility link'):
                    check.check_rootfs(self.root)
                path.unlink()
                path.symlink_to(target)

    def test_runtime_modes_manifest_and_retired_runtime_rejected(self):
        path = self.root / 'etc/init.d/wrtix-agent'
        path.chmod(0o777)
        with self.assertRaisesRegex(check.RootfsError, 'unexpected mode'):
            check.check_rootfs(self.root)
        path.chmod(0o755)
        manifest = self.root / 'usr/share/wrtix/runtime.sha256'
        content = manifest.read_bytes(); manifest.write_text('forged\n')
        with self.assertRaisesRegex(check.RootfsError, 'authoritative source'):
            check.check_rootfs(self.root)
        manifest.write_bytes(content)
        old = self.root / 'usr/libexec/dicttech-ap'; old.mkdir()
        with self.assertRaisesRegex(check.RootfsError, 'retired runtime'):
            check.check_rootfs(self.root)

    def test_personal_assets_and_preset_credentials_rejected(self):
        for relative in ('etc/dicttech-setup/identity.json', 'usr/share/dicttech-cli/authorized_keys',
                         'root/.zshrc', 'etc/wrtix/device.json', 'etc/dropbear/authorized_keys',
                         'etc/dropbear/dropbear_ed25519_host_key'):
            path = self.root / relative; path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('synthetic prohibited state\n')
            with self.assertRaises(check.RootfsError): check.check_rootfs(self.root)
            path.unlink()
            if relative.startswith('etc/dicttech-setup/'):
                path.parent.rmdir()
            if relative.startswith('usr/share/dicttech-cli/'):
                path.parent.rmdir()
        shadow = self.root / 'etc/shadow'
        shadow.write_text('root:$6$fixture$hash:0:0:99999:7:::\n')
        with self.assertRaisesRegex(check.RootfsError, 'preset root password'):
            check.check_rootfs(self.root)

    def test_nondefault_shell_and_personal_maintenance_rejected(self):
        passwd = self.root / 'etc/passwd'; original = passwd.read_text()
        passwd.write_text(original.replace('/bin/ash', '/usr/bin/zsh'))
        with self.assertRaisesRegex(check.RootfsError, 'default root shell'): check.check_rootfs(self.root)
        passwd.write_text(original)
        path = self.root / 'etc/config/network'
        path.write_text("config interface 'site_management'\n option ipaddr '192.0.2.1'\n")
        with self.assertRaisesRegex(check.RootfsError, 'preset network'): check.check_rootfs(self.root)

    def test_acme_examples_must_be_explicitly_disabled(self):
        path = self.root / 'etc/config/acme'
        path.write_text("config acme\nconfig cert 'example'\n option enabled '0'\n")
        self.assertTrue(check.check_rootfs(self.root)['passed'])
        for enabled in (" option enabled '1'\n", ''):
            path.write_text("config cert 'example'\n" + enabled)
            with self.assertRaisesRegex(check.RootfsError, 'enables ACME issuance'):
                check.check_rootfs(self.root)

    def test_wireless_identity_and_credentials_rejected_for_any_name(self):
        path = self.root / 'etc/config/wireless'
        path.write_text("config wifi-device 'radio0'\n option disabled '1'\n")
        self.assertTrue(check.check_rootfs(self.root)['passed'])
        for declaration, message in [
                ("option ssid 'Example-Site'", 'wireless identity'),
                ("option macaddr '02:00:00:00:00:01'", 'wireless identity'),
                ("option key 'synthetic-fixture'", 'Wi-Fi credentials'),
                ("list sae_password 'synthetic-fixture'", 'Wi-Fi credentials'),
                ("list r0kh 'synthetic-fixture'", 'Wi-Fi credentials'),
                ("option disabled '0'", 'duplicate preset UCI option')]:
            with self.subTest(declaration=declaration):
                path.write_text("config wifi-iface 'example'\n option disabled '1'\n " + declaration + "\n")
                with self.assertRaisesRegex(check.RootfsError, message): check.check_rootfs(self.root)
        path.write_text("config wifi-device 'radio0'\n option disabled '0'\n")
        with self.assertRaisesRegex(check.RootfsError, 'enabled preset Wi-Fi'): check.check_rootfs(self.root)

    def test_firewall_has_only_public_default_network_bindings(self):
        path = self.root / 'etc/config/firewall'
        path.write_text("config zone\n option name 'lan'\n list network 'lan'\n"
                        "config rule\n option src 'wan'\n option src_ip 'fe80::/10'\n")
        self.assertTrue(check.check_rootfs(self.root)['passed'])
        for data in ["config zone\n option name 'example_site'\n",
                     "config zone\n option name 'lan'\n list network 'site_management'\n",
                     "config rule\n option src 'example_site'\n",
                     "config rule\n option src_ip '192.0.2.10'\n",
                     "config rule\n option src_mac '02:00:00:00:00:01'\n",
                     "config include\n option path '/etc/example_site.nft'\n"]:
            with self.subTest(data=data):
                path.write_text(data)
                with self.assertRaisesRegex(check.RootfsError, 'firewall'): check.check_rootfs(self.root)

    def test_firewall_allows_only_standard_dhcpv6_reply_destination(self):
        path = self.root / 'etc/config/firewall'
        rule = (
            'config rule\n'
            " option name 'Allow-DHCPv6'\n"
            " option src 'wan'\n"
            " option proto 'udp'\n"
            " option dest_ip 'fe80::/10'\n"
            " option dest_port '546'\n"
            " option family 'ipv6'\n"
            " option target 'ACCEPT'\n"
        )
        path.write_text(rule)
        self.assertTrue(check.check_rootfs(self.root)['passed'])
        for original, replacement in (
            ('Allow-DHCPv6', 'site-rule'),
            ("'wan'", "'lan'"),
            ("'udp'", "'tcp'"),
            ('fe80::/10', '2001:db8::1'),
            ("'546'", "'547'"),
            ("'ipv6'", "'ipv4'"),
            ("'ACCEPT'", "'REJECT'"),
        ):
            with self.subTest(replacement=replacement):
                path.write_text(rule.replace(original, replacement))
                with self.assertRaisesRegex(check.RootfsError, 'site-specific firewall address'):
                    check.check_rootfs(self.root)

    def test_bbr_default_is_required(self):
        bbr = self.root / 'etc/sysctl.d/12-tcp-bbr.conf'
        self.assertIn('net.ipv4.tcp_congestion_control=bbr', bbr.read_text().splitlines())
        bbr.write_text('net.ipv4.tcp_congestion_control=cubic\n')
        with self.assertRaisesRegex(check.RootfsError, 'differ from authoritative source'):
            check.check_rootfs(self.root)

    def test_stale_runtime_and_changed_default_config_fail(self):
        for relative in ('usr/libexec/wrtix/agent', 'usr/lib/wrtmesh/helper.sh', 'etc/config/wrtmesh'):
            path = self.root / relative; before = path.read_bytes(); path.write_bytes(before + b'\n# stale fixture\n')
            with self.assertRaisesRegex(check.RootfsError, 'differ from authoritative source'):
                check.check_rootfs(self.root)
            path.write_bytes(before)

    def test_history_collector_rpc_init_and_acl_exact_postimages_required(self):
        for relative in check.HISTORY_FILES:
            with self.subTest(path=relative):
                path = self.root / relative; original = path.read_bytes(); path.write_bytes(original + b'\n# stale fixture\n')
                with self.assertRaisesRegex(check.RootfsError, 'differ from authoritative source'):
                    check.check_rootfs(self.root)
                path.write_bytes(original)
        self.assertTrue(check.check_rootfs(self.root)['passed'])

    def test_history_ui_manifest_is_locked_to_reviewed_patch(self):
        manifest = json.loads((check.REPO / 'configs/dicttech-ui-manifest.json').read_text())
        entry = manifest['patches']['wifi-history']
        self.assertEqual(entry['patch'], check.HISTORY_PATCH)
        expected = check.patch_postimage(check.REPO / entry['patch'], entry['target'])
        self.assertEqual(check.digest(expected), entry['patched_sha256'])
        # Glass intentionally hides generic page descriptions. Sampling health
        # is operational status and must remain a visible live region instead.
        status_node = next(line for line in expected.decode().splitlines()
                           if "E('p'," in line and "'wifi_history_status'" in line)
        self.assertIn("'role': 'status'", status_node)
        self.assertNotIn('cbi-map-descr', status_node)

    def test_factory_backend_and_view_require_complete_reviewed_byte_identity(self):
        for relative in check.FACTORY_FILES:
            with self.subTest(path=relative):
                path = self.root / relative; original = path.read_bytes()
                path.write_bytes(original + b'\n/* unreviewed fixture drift */\n')
                with self.assertRaises(check.RootfsError):
                    check.check_rootfs(self.root)
                path.write_bytes(original)
        self.assertTrue(check.check_rootfs(self.root)['passed'])

    def test_factory_assets_missing_symlinked_or_wrong_mode_fail(self):
        for relative in check.FACTORY_FILES:
            with self.subTest(path=relative):
                path = self.root / relative; original = path.read_bytes(); mode = path.stat().st_mode & 0o777
                path.unlink()
                with self.assertRaises(check.RootfsError):
                    check.check_rootfs(self.root)
                path.symlink_to('/not-an-owned-factory-fixture')
                with self.assertRaises(check.RootfsError):
                    check.check_rootfs(self.root)
                path.unlink(); path.write_bytes(original); path.chmod(mode | 0o002)
                with self.assertRaisesRegex(check.RootfsError, 'factory asset has unexpected mode'):
                    check.check_rootfs(self.root)
                path.chmod(mode)

    def test_factory_official_minified_hash_is_an_independent_complete_identity(self):
        # Exercise the compact-byte branch without depending on a host compiler
        # before CI builds the real official jsmin. Actual builds recheck jsmin.
        from unittest.mock import patch
        relative = 'www/luci-static/resources/view/airoha_factory/factory.js'
        path = self.root / relative; original = path.read_bytes()
        fixture = b'synthetic official-minifier output\n'; path.write_bytes(fixture)
        manifest = check.factory_policy(check.REPO)
        manifest['patches']['factory-info-view']['minified_sha256'] = check.digest(fixture)
        with patch.object(check, 'factory_policy', return_value=manifest):
            rows = check.check_factory(self.root, check.REPO, check.factory_sources(check.REPO))
            self.assertEqual(rows[-1]['format'], 'official-jsmin')
            path.write_bytes(fixture + b'changed')
            with self.assertRaisesRegex(check.RootfsError, 'official minified bytes'):
                check.check_factory(self.root, check.REPO, check.factory_sources(check.REPO))
        path.write_bytes(original)

    def test_factory_view_parent_must_not_be_group_writable(self):
        parent = self.root / 'www/luci-static/resources/view/airoha_factory'
        parent.chmod(0o775)
        with self.assertRaisesRegex(check.RootfsError, 'factory asset parent is group/other writable'):
            check.check_rootfs(self.root)

    def test_history_gate_rejects_unpatched_prepared_feed(self):
        with tempfile.TemporaryDirectory(prefix='dicttech-history-source-fixture-') as temp:
            source = Path(temp)
            patch = source / check.HISTORY_PATCH; patch.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(check.REPO / check.HISTORY_PATCH, patch)
            for relative, suffix in check.HISTORY_FILES.items():
                target = source / 'feeds/luci/applications/luci-app-wifihistory' / suffix
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(check.history_sources(check.REPO)[relative])
            self.assertEqual(check.history_sources(source), check.history_sources(check.REPO))
            path = source / 'feeds/luci/applications/luci-app-wifihistory/root/usr/sbin/wifihistory'
            path.write_text('# public stale pre-patch collector fixture\n')
            with self.assertRaisesRegex(check.RootfsError, 'prepared feed differs from reviewed history patch'):
                check.history_sources(source)

    def test_bridger_remains_opt_in_without_client_translation(self):
        bpf = self.root / 'lib/bpf/bridger-mat-bpf.o'
        bpf.touch()
        with self.assertRaisesRegex(check.RootfsError, 'bridger client MAC translation'):
            check.check_rootfs(self.root)
        bpf.unlink()
        (self.root / 'etc/config/bridger').write_text("config defaults\n\toption enabled '1'\n")
        with self.assertRaisesRegex(check.RootfsError, 'bridger must remain opt-in'):
            check.check_rootfs(self.root)

    def test_package_manifest_uses_authoritative_shared_policy(self):
        spec = importlib.util.spec_from_file_location('test_shared_policy', check.REPO / 'scripts/dicttech/check-build.py')
        policy = importlib.util.module_from_spec(spec); spec.loader.exec_module(policy)
        manifest = Path(self.temp.name) / 'packages.manifest'
        manifest.write_text(''.join(name + ' - fixture-version\n' for name in sorted(policy.REQUIRED)))
        self.assertTrue(check.check_rootfs(self.root, manifest=manifest)['passed'])
        base = manifest.read_text()
        for forbidden in (sorted(policy.FORBIDDEN)[0], 'cpufreq', 'acme-acmesh', 'ustp',
                          'naoki66-ap-defaults', 'naoki66-proxy-preserve', 'kmod-airoha-xpon',
                          'ac-agent', 'luci-app-naoki66-ota', 'rtp2httpd', 'honk'):
            manifest.write_text(base + forbidden + ' - fixture-version\n')
            with self.assertRaisesRegex(check.RootfsError, 'actual package policy mismatch'):
                check.check_rootfs(self.root, manifest=manifest)

    def test_stale_cpufreq_boot_inputs_fail_even_without_a_package_manifest(self):
        for relative in ('etc/config/cpufreq', 'etc/init.d/cpufreq',
                         'etc/uci-defaults/10-cpufreq', 'etc/uci-defaults/11-xr1710g-cpufreq-defaults',
                         'etc/rc.d/S15cpufreq'):
            with self.subTest(relative=relative):
                path = self.root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.symlink_to('/missing-retired-cpufreq')
                with self.assertRaisesRegex(check.RootfsError, 'unsupported AN7581 cpufreq'):
                    check.check_rootfs(self.root)
                path.unlink()
        self.assertTrue(check.check_rootfs(self.root)['passed'])

    def test_symlinked_runtime_parent_is_rejected_without_following_it(self):
        lib = self.root / 'usr/libexec'; shutil.rmtree(lib); lib.symlink_to('/unowned-fixture')
        with self.assertRaisesRegex(check.RootfsError, 'symlinked parent'):
            check.check_rootfs(self.root)

    def test_world_writable_rpc_script_and_group_writable_import_or_parent_fail(self):
        for relative, mode in [('usr/share/rpcd/ucode/luci', 0o666),
                               ('usr/share/ucode/luci/sys.uc', 0o664),
                               ('usr/libexec/rpcd/luci.fan', 0o777),
                               ('usr/share/rpcd', 0o775)]:
            path = self.root / relative; before = path.stat().st_mode & 0o777
            path.chmod(mode)
            with self.assertRaisesRegex(check.RootfsError, 'group/other writable'):
                check.check_rootfs(self.root)
            path.chmod(before)

    def test_missing_empty_or_symlinked_rpc_plugin_fails(self):
        path = self.root / 'usr/share/rpcd/ucode/luci'; original = path.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(check.RootfsError, 'required LuCI RPC file'):
            check.check_rootfs(self.root)
        path.write_bytes(b'')
        with self.assertRaisesRegex(check.RootfsError, 'required LuCI RPC file'):
            check.check_rootfs(self.root)
        path.unlink(); path.symlink_to('/unowned-fixture')
        with self.assertRaisesRegex(check.RootfsError, 'not a regular file/directory'):
            check.check_rootfs(self.root)
        path.unlink(); path.write_bytes(original)


if __name__ == '__main__':
    unittest.main(verbosity=2)
