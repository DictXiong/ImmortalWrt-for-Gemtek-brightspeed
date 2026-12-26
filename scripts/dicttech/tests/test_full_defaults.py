#!/usr/bin/env python3
# This file was generated entirely by AI.
# It has not been reviewed line by line by a human.
# SPDX-License-Identifier: GPL-2.0-only
"""Public defaults preserve choices; fixtures never touch host network state."""
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
BOARD = ROOT / 'package/network/config/airoha-an7581-mt7996-board/files/etc'
FIREWALL = ROOT / 'target/linux/airoha/an7581/base-files/etc/uci-defaults/18-xr1710g-firewall-defaults'
MIGRATE = ROOT / 'target/linux/airoha/an7581/base-files/etc/uci-defaults/22_airoha-network-migrate-v4'


class FullDefaults(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='full-defaults-fixture-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'bin').mkdir()
        (self.root / 'system.sh').write_text('board_name() { echo gemtek,xr1710g; }\n')
        self.state = self.root / 'state.json'
        self.state.write_text('{}')
        tool = self.root / 'bin/uci'
        tool.write_text('#!' + os.sys.executable + '\n' + '''import json,pathlib,sys
p=pathlib.Path(''' + repr(str(self.state)) + '''); state=json.loads(p.read_text())
args=[a for a in sys.argv[1:] if a!='-q']
if args[0]=='get':
 if args[1] not in state: sys.exit(1)
 print(state[args[1]])
elif args[0]=='set':
 key,value=args[1].split('=',1); state[key]=value; p.write_text(json.dumps(state))
elif args[0]!='commit': sys.exit(5)
''')
        tool.chmod(0o755)

    def run_script(self, source, replacements=(), **environment):
        text = source.read_text().replace('/lib/functions/system.sh', str(self.root / 'system.sh'))
        for old, new in replacements: text = text.replace(old, str(new))
        script = self.root / 'script.sh'; script.write_text(text)
        result = subprocess.run(['/bin/sh', str(script)], env={**os.environ, **environment, 'PATH':str(self.root / 'bin') + ':' + os.environ['PATH']}, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_ui_default_preserves_installed_theme_and_language(self):
        script = ROOT / 'package/dicttech/xr1710g-full/files/95-dicttech-theme'
        web = self.root / 'www'
        native = self.root / 'ucode'
        legacy = self.root / 'lua'
        for name in ('glass', 'maofan', 'custom', 'retired'):
            (web / 'luci-static' / name).mkdir(parents=True)
        for name in ('glass', 'maofan'):
            (native / name).mkdir(parents=True)
            (native / name / 'header.ut').touch()
        (legacy / 'custom').mkdir(parents=True)
        (legacy / 'custom/header.htm').touch()
        for selected, expected in [(None, 'maofan'), ('bootstrap', 'maofan'), ('retired', 'maofan'),
                                   ('maofan', 'maofan'), ('glass', 'glass'), ('custom', 'custom')]:
            with self.subTest(selected=selected):
                state = {'luci.main.lang': 'en', 'luci.themes.Glass': '/luci-static/glass'}
                if selected:
                    state['luci.main.mediaurlbase'] = '/luci-static/' + selected
                self.state.write_text(json.dumps(state))
                state['luci.main.mediaurlbase'] = '/luci-static/' + expected
                for _ in range(2):
                    self.run_script(script, (('/www$media', str(web) + '$media'),
                                             ('/usr/share/ucode/luci/template/themes', native),
                                             ('/usr/lib/lua/luci/view/themes', legacy)))
                    self.assertEqual(json.loads(self.state.read_text()), state)

    def test_existing_firewall_offload_choices_survive(self):
        before = {'firewall.@defaults[0].flow_offloading':'0', 'firewall.@defaults[0].flow_offloading_hw':'0'}
        self.state.write_text(json.dumps(before)); self.run_script(FIREWALL)
        self.assertEqual(json.loads(self.state.read_text()), before)

    def test_only_missing_firewall_defaults_are_filled(self):
        self.state.write_text(json.dumps({'firewall.@defaults[0].flow_offloading':'0'}))
        self.run_script(FIREWALL)
        self.assertEqual(json.loads(self.state.read_text()), {'firewall.@defaults[0].flow_offloading':'0', 'firewall.@defaults[0].flow_offloading_hw':'1'})
        self.assertNotIn('/etc/init.d/', FIREWALL.read_text())

    def test_full_marker_skips_upstream_wifi_rewrites(self):
        marker = self.root / 'full'; marker.write_text('XR1710G Full\n')
        defaults = FIREWALL.with_name('17-xr1710g-wifi-defaults')
        before = {'wireless.radio1.channel': '149', 'wireless.radio2.channel': '69',
                  'wireless.radio1.disabled': '1', 'wireless.radio2.country': 'JP'}
        self.state.write_text(json.dumps(before))
        # No upstream helper libraries are available after the Full guard.
        for source in (BOARD / 'board.d/03_wifi_defaults', BOARD / 'uci-defaults/03_wireless', defaults):
            self.run_script(source, [('/etc/xr1710g-full', marker)])
        self.assertEqual(json.loads(self.state.read_text()), before)

    def test_wifi_hotplug_skips_full_and_other_boards_before_reload(self):
        hotplug = FIREWALL.parents[1] / 'hotplug.d/ieee80211/20-xr1710g-wifi-defaults'
        board = self.root / 'board_name'
        marker = self.root / 'full'
        defaults = self.root / 'wifi-defaults'
        for script in (defaults, self.root / 'bin/ubus'):
            script.write_text('#!/bin/sh\nuci set "test.called=1"\n')
            script.chmod(0o755)
        for name, full in (('gemtek,xr1710g', True), ('gemtek,xr1710g-ubi', False),
                           ('gemtek,w1700k-ubi', False), ('gemtek,w1701k-ubi', False)):
            with self.subTest(board=name, full=full):
                board.write_text(name + '\n')
                if full:
                    marker.touch()
                else:
                    marker.unlink(missing_ok=True)
                self.run_script(hotplug, [('/etc/xr1710g-full', marker), ('/tmp/sysinfo/board_name', board),
                                         ('/etc/uci-defaults/17-xr1710g-wifi-defaults', defaults)], ACTION='add')
                self.assertTrue(defaults.exists())
                self.assertEqual(json.loads(self.state.read_text()), {})

    def test_full_ignores_naoki_ap_marker_and_preserves_firewall_disable(self):
        marker = self.root / 'full'; marker.touch()
        variant = self.root / 'variant'; variant.write_text('ap\n')
        board = self.root / 'board_name'; board.write_text('gemtek,xr1710g\n')
        firewall = self.root / 'firewall'
        firewall.write_text('#!/bin/sh\nif [ "$1" = enabled ]; then exit "$DISABLED"; fi\nuci set "test.called=$1"\n')
        firewall.chmod(0o755)
        for name in ('logger', 'lock'):
            stub = self.root / 'bin' / name
            stub.write_text('#!/bin/sh\nexit 0\n')
            stub.chmod(0o755)
        paths = [('/etc/xr1710g-full', marker), ('/usr/share/naoki66-firmware/variant', variant),
                 ('/tmp/sysinfo/board_name', board), ('/etc/init.d/firewall', firewall),
                 ('/var/run', self.root), ('sleep 2', ':')]
        self.run_script(FIREWALL, paths)
        self.assertEqual(json.loads(self.state.read_text()), {'firewall.@defaults[0].flow_offloading': '1',
                                                             'firewall.@defaults[0].flow_offloading_hw': '1'})
        for disabled in ('1', '0'):
            self.state.write_text('{}')
            self.run_script(BOARD / 'hotplug.d/net/99-ppe-reload', paths,
                            ACTION='add', DEVICE='phy0-ap0', DISABLED=disabled)
            self.assertEqual(json.loads(self.state.read_text()), {} if disabled == '1' else {'test.called': 'reload'})

    def test_registered_network_is_not_reinterpreted(self):
        marker = self.root / 'identity.json'; marker.write_text('{}')
        self.run_script(MIGRATE, [('/etc/wrtix/identity.json', marker)])
        self.assertEqual(self.state.read_text(), '{}')

    def test_w1700k_and_w1701k_use_hardware_dhcp_client_id_without_xr1710g_port_migration(self):
        functions = self.root / 'functions.sh'
        functions.write_text('config_load() { :; }\nconfig_foreach() { exit 10; }\n'
                             'config_get() { case "$3" in proto) proto=dhcp;; esac; }\n')
        for board in ('gemtek,w1700k-ubi', 'gemtek,w1701k-ubi'):
            self.state.write_text('{}')
            (self.root / 'system.sh').write_text(f'board_name() {{ echo {board}; }}\n')
            self.run_script(MIGRATE, [('/lib/functions.sh', functions)])
            self.assertEqual(json.loads(self.state.read_text()), {'network.wan.sendclientid': 'hardware'})

    def role_inputs(self, role):
        marker = self.root / 'role'; marker.write_text(role + '\n')
        network = self.root / 'network'
        fresh = self.root / 'fresh'
        for name in ('dnsmasq', 'odhcpd'):
            script = self.root / name
            script.write_text('#!/bin/sh\ntest "$1" = disable && echo ' + name + ' >> ' + shlex.quote(str(self.root / 'disabled')) + '\n')
            script.chmod(0o755)
        return marker, network, fresh

    def test_role_preinit_retained_config_and_gateway_are_untouched(self):
        source = ROOT / 'package/dicttech/xr1710g-full/files/81_xr1710g_network_role'
        for role, retained, expected in [('gateway', False, False), ('ap', True, False), ('ap', False, True)]:
            marker, network, fresh = self.role_inputs(role)
            if retained: network.write_text('retained settings')
            elif network.exists(): network.unlink()
            if fresh.exists(): fresh.unlink()
            text = source.read_text().replace('/etc/xr1710g-network-role', str(marker)).replace('/etc/config/network', str(network)).replace('/tmp/xr1710g-fresh-ap', str(fresh))
            script = self.root / 'preinit.sh'
            script.write_text('boot_hook_add() { :; }\n' + text + '\nxr1710g_prepare_network_role\n')
            subprocess.run(['/bin/sh', str(script)], check=True)
            self.assertEqual(fresh.exists(), expected)

    def test_ap_disables_servers_only_on_fresh_boot(self):
        source = ROOT / 'package/dicttech/xr1710g-full/files/99-xr1710g-network-role'
        marker, network, fresh = self.role_inputs('ap')
        self.state.write_text(json.dumps({'network.lan.proto': 'dhcp'}))
        replacements = [('/etc/xr1710g-network-role', marker), ('/tmp/xr1710g-fresh-ap', fresh),
                        ('/etc/init.d/dnsmasq', self.root / 'dnsmasq'), ('/etc/init.d/odhcpd', self.root / 'odhcpd')]
        self.run_script(source, replacements)
        self.assertFalse((self.root / 'disabled').exists())
        fresh.touch()
        self.run_script(source, replacements)
        state = json.loads(self.state.read_text())
        self.assertEqual(state['dhcp.lan.ignore'], '1')
        for option in ('dhcpv4', 'dhcpv6', 'ra', 'ndp'):
            self.assertEqual(state['dhcp.lan.' + option], 'disabled')
        self.assertEqual((self.root / 'disabled').read_text().splitlines(), ['dnsmasq', 'odhcpd'])
        self.assertFalse(fresh.exists())
        self.run_script(source, replacements)
        self.assertEqual((self.root / 'disabled').read_text().splitlines(), ['dnsmasq', 'odhcpd'])

    def test_board_roles_choose_expected_physical_topology(self):
        source = ROOT / 'target/linux/airoha/an7581/base-files/etc/board.d/02_network'
        functions = self.root / 'board-functions.sh'
        functions.write_text('board_config_update() { :; }\nboard_config_flush() { :; }\nucidef_set_hostname() { :; }\nucidef_set_interface_lan() { uci set "network.lan.ports=$1"; uci set "network.lan.proto=$2"; }\nucidef_set_interfaces_lan_wan() { uci set "network.lan.ports=$1"; uci set "network.wan.device=$2"; }\n')
        for board, lan, wan in (('gemtek,xr1710g', 'lan2 lan3 lan4', 'wan'),
                               ('gemtek,xr1710g-ubi', 'lan2 lan3 lan4', 'wan'),
                               ('gemtek,w1700k-ubi', 'lan2 lan3 lan4', 'wan'),
                               ('gemtek,w1701k-ubi', 'lan2', 'lan1')):
            (self.root / 'system.sh').write_text(f'board_name() {{ echo {board}; }}\n')
            for role in ('gateway', 'ap'):
                marker, _, _ = self.role_inputs(role)
                self.state.write_text('{}')
                self.run_script(source, [('/lib/functions/uci-defaults.sh', functions), ('/etc/xr1710g-network-role', marker)])
                state = json.loads(self.state.read_text())
                if role == 'ap':
                    self.assertEqual(state, {'network.lan.ports': f'{wan} {lan}', 'network.lan.proto': 'dhcp'})
                else:
                    self.assertEqual(state, {'network.lan.ports': lan, 'network.wan.device': wan})

    def test_failsafe_ports_match_the_recovery_boards(self):
        helper = ROOT / 'package/system/procd/files/xr-failsafe-network.sh'
        for board, ports in (('gemtek,xr1710g', 'wan lan2 lan3 lan4'),
                             ('gemtek,w1700k-ubi', 'wan lan2 lan3 lan4'),
                             ('gemtek,w1701k-ubi', 'lan1 lan2'),
                             ('gemtek,xr1710g-ubi', '')):
            with self.subTest(board=board):
                result = subprocess.run(['/bin/sh', '-c',
                                         'board_name() { echo "$board"; }; . "$1"; xr_failsafe_ports',
                                         'sh', str(helper)], env={**os.environ, 'board': board},
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0 if ports else 1)
                self.assertEqual(result.stdout.strip(), ports)

    def test_w1700k_profile_rejects_mixed_targets_and_other_layouts(self):
        spec = importlib.util.spec_from_file_location('full_policy', ROOT / 'scripts/dicttech/check-build.py')
        policy = importlib.util.module_from_spec(spec); spec.loader.exec_module(policy)
        config = self.root / 'w1700k.config'
        config.write_text((ROOT / 'configs/xr1710g-full.config').read_text().replace(
            'DEVICE_gemtek_xr1710g=y', 'DEVICE_gemtek_w1700k-ubi=y'))
        policy.config(config, 'ubi', device='w1700k')
        with self.assertRaisesRegex(ValueError, 'Unsupported Full'):
            policy.config(config, 'legacy', device='w1700k')
        with self.assertRaisesRegex(ValueError, 'select only'):
            policy.config(config, 'ubi', device='w1701k')
        config.write_text(config.read_text() + '\nCONFIG_TARGET_airoha_an7581_DEVICE_gemtek_w1701k-ubi=y\n')
        with self.assertRaisesRegex(ValueError, 'select only'):
            policy.config(config, 'ubi', device='w1700k')

    def test_full_selection_has_routing_stack_and_no_personal_packages(self):
        spec=importlib.util.spec_from_file_location('full_policy', ROOT / 'scripts/dicttech/check-build.py')
        policy=importlib.util.module_from_spec(spec); spec.loader.exec_module(policy)
        result=policy.config(ROOT / 'configs/xr1710g-full.config', 'legacy')
        required=set(result['required_packages'])
        self.assertTrue({'dnsmasq','odhcpd-ipv6only','ppp','ppp-mod-pppoe','luci-proto-ppp'} <= required)
        self.assertTrue({'cli-profile','dicttech-setup','ap-profile'} <= policy.FORBIDDEN)
        w1701k = self.root / 'w1701k.config'
        w1701k.write_text((ROOT / 'configs/xr1710g-full.config').read_text().replace(
            'DEVICE_gemtek_xr1710g=y', 'DEVICE_gemtek_w1701k-ubi=y'))
        self.assertEqual(policy.config(w1701k, 'ubi', device='w1701k')['required_packages'],
                         result['required_packages'])
        with self.assertRaisesRegex(ValueError, 'requested device and layout'):
            policy.config(w1701k, 'ubi')
        complete = w1701k.read_text()
        self.assertIn('# CONFIG_PACKAGE_ustp is not set', complete.splitlines())
        w1701k.write_text(complete + 'CONFIG_PACKAGE_ustp=y\n')
        with self.assertRaisesRegex(ValueError, 'ustp'):
            policy.config(w1701k, 'ubi', device='w1701k')
        w1701k.write_text(complete + 'CONFIG_BRIDGER_CLIENT_BRIDGE=y\n')
        with self.assertRaisesRegex(ValueError, 'bridger client MAC translation'):
            policy.config(w1701k, 'ubi', device='w1701k')
        for package in ('luci-theme-maofan', 'luci-app-maofan', 'maofan-data', 'maofan-stun',
                        'luci-theme-glass', 'kmod-tcp-bbr'):
            with self.subTest(package=package):
                w1701k.write_text(complete.replace(f'CONFIG_PACKAGE_{package}=y\n', ''))
                with self.assertRaisesRegex(ValueError, package):
                    policy.config(w1701k, 'ubi', device='w1701k')


if __name__ == '__main__': unittest.main()
