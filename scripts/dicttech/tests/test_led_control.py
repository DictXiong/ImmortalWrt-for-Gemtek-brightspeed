#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the real LED service without touching a router or host sysfs."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT / 'target/linux/airoha'
IMAGE = Path(os.environ['LED_ROOTFS']) if 'LED_ROOTFS' in os.environ else None
SERVICE = (IMAGE or ROOT / 'package/base-files/files') / 'etc/init.d/led'
BOARDS = (IMAGE or TARGET / 'an7581/base-files') / 'etc/board.d/01_leds'


class LedControl(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root / 'var/run'
        self.run.mkdir(parents=True)
        self.leds = self.root / 'sys/class/leds'
        self.leds.mkdir(parents=True)
        self.shell = ['sh']
        if IMAGE:
            self.shell = ['qemu-aarch64', '-L', str(IMAGE), str(IMAGE / 'bin/busybox'), 'ash']

    def test_phy_mask(self):
        (self.root / 'linux').mkdir()
        (self.root / 'linux/phy.h').touch()
        program = self.root / 'mask'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-I', self.root, '-I', TARGET / 'files-6.18/include',
                        Path(__file__).with_name('test_led_mask.c'), '-o', program], check=True)
        subprocess.run([program], check=True)

    def led(self, name, trigger='none', brightness=0):
        d = self.leds / name
        d.mkdir()
        (d / 'brightness').write_text(str(brightness))
        (d / 'trigger').write_text(f'[{trigger}]')
        return d

    def isolated_service(self):
        script = SERVICE.read_text()
        for prefix in ('/sys/', '/var/run/', '/usr/libexec/'):
            script = script.replace(prefix, str(self.root) + prefix)
        return script

    @unittest.skipUnless(IMAGE, 'requires a built rootfs and qemu-aarch64')
    def test_apply_with_target_uci(self):
        # Feed rc.common and the installed service through target ash. Only
        # sysfs, state and the private UCI config directory are substituted.
        for key in ('system', '@system[-1]'):
            cfg = self.root / 'system'
            section = 'system' if key == 'system' else ''
            cfg.write_text(f"""config system {section}
    option hostname 'travel'
config led 'custom'
    option name 'Status'
    option sysfs 'green:status'
    option trigger 'timer'
    option delayon '200'
    option delayoff '300'
""")
            status = self.leds / 'green:status'
            if not status.exists():
                self.led(status.name, brightness=1)
            (status / 'trigger').write_text('[none]')
            (status / 'brightness').write_text('1')
            (self.run / 'led.state').unlink(missing_ok=True)
            (self.root / 'delta').mkdir(exist_ok=True)
            command = ['qemu-aarch64', '-L', str(IMAGE), str(IMAGE / 'sbin/uci'),
                       '-c', str(self.root), '-t', str(self.root / 'delta')]

            def uci(*args):
                return subprocess.check_output([*command, *args], text=True).strip()

            def invoke(action):
                from shlex import join
                wrapper = 'uci() { ' + join(command) + ' "$@"; }\n'
                functions = (IMAGE / 'lib/functions.sh').read_text()
                functions = functions.replace('/lib/config/uci.sh', str(self.root / 'uci.sh'))
                (self.root / 'uci.sh').write_text((IMAGE / 'lib/config/uci.sh').read_text()
                                                   .replace('/sbin/uci', 'uci'))
                (self.root / 'functions.sh').write_text(functions)
                rc = (IMAGE / 'etc/rc.common').read_text()
                rc = rc.replace('$IPKG_INSTROOT/lib/functions.sh', str(self.root / 'functions.sh'))
                rc = rc.replace('$IPKG_INSTROOT/lib/functions/service.sh', str(IMAGE / 'lib/functions/service.sh'))
                (self.root / 'rc').write_text(wrapper + rc)
                (self.root / 'led').write_text(self.isolated_service())
                result = subprocess.run([*self.shell, 'rc', './led', action], cwd=self.root,
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, '')

            invoke('boot')
            self.assertEqual((status / 'delay_on').read_text().strip(), '200')
            (status / 'trigger').write_text('[timer]')
            uci('set', f'system.{key}.leds_off=1')
            uci('commit', 'system')
            self.assertIn("option leds_off '1'", cfg.read_text())
            invoke('reload')
            self.assertEqual((status / 'brightness').read_text().strip(), '0')
            self.assertTrue((self.run / 'led.off').is_file())
            (status / 'trigger').write_text('[none]')
            uci('set', 'system.custom.delayon=450')
            uci('commit', 'system')
            invoke('reload')
            self.assertEqual((status / 'delay_on').read_text().strip(), '200')
            uci('delete', f'system.{key}.leds_off')
            uci('commit', 'system')
            before = uci('export', 'system')
            invoke('reload')
            self.assertFalse((self.run / 'led.off').exists())
            self.assertEqual((status / 'trigger').read_text().strip(), 'timer')
            self.assertEqual((status / 'delay_on').read_text().strip(), '450')
            self.assertEqual((status / 'delay_off').read_text().strip(), '300')
            self.assertEqual(uci('export', 'system'), before)

    def service(self, off, name=''):
        # sysfs reads back the selected trigger in brackets, even after
        # userspace wrote a bare trigger name on the previous invocation.
        for trigger in self.leds.glob('*/trigger'):
            current = trigger.read_text().strip()
            if '[' not in current:
                trigger.write_text(f'[{current}]')
        script = self.isolated_service()
        script = """
extra_command() { :; }
uci() { [ "$3" = 'system.@system[-1].leds_off' ] || exit 3; echo "$OFF"; }
config_load() { :; }
config_foreach() {
    while read -r cfg sysfs_name device modes; do
        "$1" "$cfg" "$3"
    done < rules
}
config_get() {
    case "$3" in
        sysfs) sysfs=$sysfs_name;;
        dev) dev=$device;;
        mode) mode=$modes;;
        trigger) trigger=netdev;;
        *) export "$1=$4";;
    esac
}
config_get_bool() { config_get "$@"; }
""" + script + '\nstart "$NAME"\n'
        result = subprocess.run(self.shell, input=script, text=True, capture_output=True,
                                cwd=self.root, env=dict(os.environ, OFF=str(int(off)), NAME=name))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')

    def board_rules(self, board):
        script = BOARDS.read_text().replace('. /lib/functions/uci-defaults.sh', """
board_name() { echo "$BOARD"; }
board_config_update() { :; }
board_config_flush() { :; }
ucidef_set_led_netdev() { echo "$1 $3 $4 $5"; }
""")
        data = subprocess.check_output(self.shell, input=script, text=True,
                                       env=dict(os.environ, BOARD='gemtek,' + board))
        (self.root / 'rules').write_text(data)
        return [line.split() for line in data.splitlines()]

    def exercise(self, board, rtl_c=False):
        status = self.led('green:status', brightness=1)
        radio = self.led('mt76-phy0', 'phy0tpt')
        rules = self.board_rules(board)
        phy_controls = []
        if not rtl_c:
            for addr in ('0e', '0f') if board == 'w1701k-ubi' else ('05', '08'):
                dev = self.root / 'sys/bus/mdio_bus/devices' / ('mt7530-0:' + addr)
                dev.mkdir(parents=True)
                control = dev / 'leds_off'
                control.touch()
                phy_controls.append(control)
                if board == 'w1701k-ubi':
                    for color in ('green', 'yellow'):
                        led = self.led(f'{dev.name}:{color}:lan-{15-int(addr, 16)+1}', brightness=1)
                        (led / 'device').symlink_to(dev)
        ports = {}
        for _, name, device, *modes in rules:
            if not rtl_c and name.startswith('mt7530-'):
                continue
            led = self.led(name)
            ports[led] = (device, modes)
            for key in ['link', 'link_10', 'link_100', 'link_1000', 'tx', 'rx', *modes]:
                (led / key).write_text('1')
        self.assertEqual(len(ports), 0 if board == 'w1701k-ubi' else 8 if rtl_c else 4)
        self.service(False)
        self.assertTrue(all(not path.read_text() for path in phy_controls))
        for cold in (False, True):
            if cold:
                for f in self.run.iterdir():
                    f.unlink()
                self.service(True, 'green:status')
                self.assertEqual((status / 'brightness').read_text().strip(), '1')
            (radio / 'trigger').write_text('[phy0tpt]')
            self.service(True)
            state = (self.run / 'led.state').read_bytes()
            self.service(True)
            self.assertEqual((self.run / 'led.state').read_bytes(), state)
            self.assertTrue(all(path.read_text().strip() == '1' for path in phy_controls))
            for led in self.leds.iterdir():
                # Gated PHY outputs keep their own rules while masked.
                expected = '1' if (led / 'device').exists() else '0'
                self.assertEqual((led / 'brightness').read_text().strip(), expected)
            (radio / 'trigger').write_text('[none]')
            (radio / 'brightness').write_text('255')
            self.service(True, radio.name)
            self.assertEqual((radio / 'brightness').read_text().strip(), '0')
            self.service(False, radio.name)
            self.assertFalse((self.run / 'led.off').exists())
            self.assertEqual((status / 'brightness').read_text().strip(), '1')
            self.assertEqual((radio / 'trigger').read_text().strip(), 'phy0tpt')
            self.assertTrue(all(path.read_text().strip() == '0' for path in phy_controls))
            for led, (device, modes) in ports.items():
                self.assertEqual((led / 'trigger').read_text().strip(), 'netdev')
                self.assertEqual((led / 'device_name').read_text().strip(), device)
                for key in ['link', 'link_10', 'link_100', 'link_1000', 'tx', 'rx', *modes]:
                    self.assertEqual((led / key).read_text().strip(), str(int(key in modes)))

    def test_xr1710g(self):
        self.exercise('xr1710g')

    def test_w1700k_n(self):
        self.exercise('w1700k-ubi')

    def test_w1700k_ce(self):
        self.exercise('w1700k-ubi', rtl_c=True)

    def test_w1701k(self):
        self.exercise('w1701k-ubi')


if __name__ == '__main__':
    unittest.main()
