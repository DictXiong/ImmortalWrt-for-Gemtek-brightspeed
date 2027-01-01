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
IMAGE = Path(os.environ['LED_ROOTFS']).resolve() if 'LED_ROOTFS' in os.environ else None
SERVICE = (IMAGE or ROOT / 'package/base-files/files') / 'etc/init.d/led'
BOARDS = (IMAGE or TARGET / 'an7581/base-files') / 'etc/board.d/01_leds'
PORTS = (IMAGE or TARGET / 'an7581/base-files') / 'lib/functions/port-leds.sh'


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
        script = SERVICE.read_text().replace('/lib/functions/port-leds.sh', str(PORTS))
        for prefix in ('/sys/', '/var/run/', '/usr/libexec/'):
            script = script.replace(prefix, str(self.root) + prefix)
        # sysfs wraps the active trigger in brackets on every read, even
        # when restore and snapshot happen in a single service invocation.
        return r"""
sed() {
    case "$3" in
        */sys/class/leds/*/trigger)
            value=$(cat "$3")
            case "$value" in
                *'['*) command sed "$@";;
                *) printf '[%s]\n' "$value" | command sed "$1" "$2";;
            esac
            ;;
        *) command sed "$@";;
    esac
}
""" + script

    @unittest.skipUnless(IMAGE, 'requires a built rootfs and qemu-aarch64')
    def test_apply_with_target_uci(self):
        # Feed rc.common and the installed service through target ash. Only
        # sysfs, state and the private UCI config directory are substituted.
        config = self.root / 'config'
        config.mkdir()
        for key in ('system', '@system[-1]'):
            cfg = config / 'system'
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
                       '-c', str(config), '-t', str(self.root / 'delta')]

            def uci(*args):
                result = subprocess.run([*command, *args], check=True, text=True, capture_output=True)
                self.assertEqual(result.stderr, '')
                return result.stdout.strip()

            def invoke(action, *params, now='12:00'):
                from shlex import join
                wrapper = 'uci() { ' + join(command) + ' "$@"; }\n'
                wrapper += 'date() { echo ' + now + '; }\n'
                functions = (IMAGE / 'lib/functions.sh').read_text()
                functions = functions.replace('/lib/config/uci.sh', str(self.root / 'uci.sh'))
                (self.root / 'uci.sh').write_text((IMAGE / 'lib/config/uci.sh').read_text()
                                                   .replace('/sbin/uci', 'uci'))
                (self.root / 'functions.sh').write_text(functions)
                rc = (IMAGE / 'etc/rc.common').read_text()
                rc = rc.replace('$IPKG_INSTROOT/lib/functions.sh', str(self.root / 'functions.sh'))
                rc = rc.replace('$IPKG_INSTROOT/lib/functions/service.sh', str(IMAGE / 'lib/functions/service.sh'))
                (self.root / 'rc').write_text(wrapper + rc)
                (self.root / 'led').write_text('board_name() { echo gemtek,xr1710g; }\n' +
                                               self.isolated_service())
                result = subprocess.run([*self.shell, 'rc', './led', action, *params], cwd=self.root,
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

            # Use the real target parser, command dispatcher and UCI.
            # The clock is simulated. Neither timers nor immediate
            # actions should commit a change or modify a user's LED rule.
            uci('set', f'system.{key}.leds_off=schedule')
            uci('set', f'system.{key}.leds_start=23:50')
            uci('set', f'system.{key}.leds_end=08:09')
            uci('set', f'system.{key}.leds_ports=0')
            uci('commit', 'system')
            before = cfg.read_bytes()
            invoke('reload', now='23:50')
            self.assertEqual((self.run / 'led.off').read_text().strip(), 'status')
            self.assertEqual((self.run / 'led.state').read_text().split(), ['green:status', 'none', '1'])
            invoke('turnon', now='00:01')
            invoke('tick', now='08:08')
            self.assertFalse((self.run / 'led.off').exists())
            self.assertEqual((status / 'trigger').read_text().strip(), 'timer')
            invoke('tick', now='08:09')
            self.assertFalse((self.run / 'led.override').exists())
            invoke('turnoff', 'all', now='11:00')
            self.assertEqual((self.run / 'led.off').read_text().strip(), 'all')
            invoke('reload', now='11:01')
            self.assertFalse((self.run / 'led.off').exists())
            self.assertFalse((self.run / 'led.override').exists())
            self.assertEqual((status / 'delay_on').read_text().strip(), '450')
            self.assertEqual(cfg.read_bytes(), before)
            self.assertEqual(uci('changes'), '')

            # Check the default and a user override together under rc.common.
            green = self.led('lan3:green')
            amber = self.led('lan3:amber')
            for led in (green, amber):
                for attr in ('tx', 'rx', 'link', 'link_1000'):
                    (led / attr).write_text('0')
            uci('set', 'system.activity=led')
            uci('set', 'system.activity.sysfs=lan3:amber')
            uci('set', 'system.activity.trigger=netdev')
            uci('set', 'system.activity.dev=lan4')
            uci('set', 'system.activity.mode=rx')
            uci('commit', 'system')
            unchanged = cfg.read_bytes()
            invoke('reload')
            invoke('turnoff', 'ports')
            for led in (green, amber):
                (led / 'trigger').write_text('[none]')
                (led / 'device_name').write_text('')
                for attr in ('tx', 'rx', 'link'):
                    (led / attr).write_text('0')
            invoke('turnon')
            self.assertEqual((green / 'device_name').read_text().strip(), 'lan3')
            self.assertEqual((green / 'link').read_text().strip(), '1')
            self.assertEqual((amber / 'device_name').read_text().strip(), 'lan4')
            self.assertEqual((amber / 'rx').read_text().strip(), '1')
            self.assertEqual((amber / 'tx').read_text().strip(), '0')
            self.assertEqual(cfg.read_bytes(), unchanged)
            self.assertEqual(uci('changes'), '')
            invoke('reload')
            for led in (green, amber):
                for f in led.iterdir():
                    f.unlink()
                led.rmdir()

    def service(self, off, name='', *, action='start', now='00:00', start='', end='',
                status='', ports='', board='', mock='', expected=0):
        script = self.isolated_service()
        script = """
extra_command() { :; }
board_name() { echo "$BOARD"; }
uci() {
    case "$3" in
        'system.@system[-1].leds_off') echo "$OFF";;
        'system.@system[-1].leds_start') echo "$FROM";;
        'system.@system[-1].leds_end') echo "$TO";;
        'system.@system[-1].leds_status') echo "$STATUS";;
        'system.@system[-1].leds_ports') echo "$PORTS";;
        *) exit 3;;
    esac
}
date() { echo "$NOW"; }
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
""" + script + mock + '\n"$ACTION" "$NAME"\n'
        env = dict(os.environ, BOARD='gemtek,' + board, NAME=name, ACTION=action, FROM=start, TO=end,
                   STATUS=status, PORTS=ports, NOW=now, OFF=str(int(off)) if isinstance(off, bool) else off)
        result = subprocess.run(self.shell, input=script, text=True, capture_output=True,
                                cwd=self.root, env=env)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertEqual(result.stderr, '')

    def test_hardware_only_modes(self):
        led = self.led('lan3:amber')
        for attr in ('tx', 'rx'):
            (led / attr).write_text('0')
        # A driver may require both tx and rx. The kernel stores tx even
        # though that single flag is not supported as a final mode.
        mock = r"""
echo() {
    command echo "$@"
    [ "${path##*/}:$1" != tx:1 ]
}
"""
        (self.root / 'rules').write_text('activity lan3:amber lan3 tx rx\n')
        self.service(False, mock=mock)
        self.assertEqual((led / 'rx').read_text().strip(), '1')
        self.assertFalse((self.run / 'led.retry').exists())
        (self.root / 'rules').write_text('activity lan3:amber lan3 tx\n')
        self.service(False, mock=mock, expected=1)
        self.assertTrue((self.run / 'led.retry').exists())

    def test_schedule(self):
        status = self.led('green:status', brightness=1)
        port = self.led('green:lan-4', brightness=1)
        (self.root / 'rules').touch()

        def check(clock, dark, **options):
            with self.subTest(clock=clock, **options):
                self.service('schedule', now=clock, **options)
                for led in [status, port]:
                    self.assertEqual((led / 'brightness').read_text().strip(), '0' if dark else '1')

        # S95done has to finish before we take a snapshot. S96led must
        # then enforce the policy even when booting in the middle of it.
        check('00:20', False, name=status.name)
        check('00:20', True)
        for clock, dark in [('07:59', True), ('08:00', False), ('21:59', False),
                            ('22:00', True), ('23:59', True), ('00:00', True),
                            ('10:00', False), ('01:30', True), ('11:00', False)]:
            check(clock, dark, action='tick')
        for clock, dark in [('08:59', False), ('09:00', True), ('09:08', True), ('09:09', False)]:
            check(clock, dark, action='tick', start='09:00', end='09:09')
        check('23:00', True)
        for invalid in ['08:00', '24:00', '1:00', '00:60', '-1:00', '3*4', '12:00:00']:
            check('23:00', False, start=invalid)
        check('23:00', False, status='0', ports='0')
        check('23:00', False, ports='invalid')
        self.service(False)
        self.assertFalse((self.run / 'led.off').exists())

    def test_temporary(self):
        status = self.led('green:status', brightness=1)
        port = self.led('lan3:amber', brightness=1)
        (self.root / 'rules').touch()

        def check(action, clock, expected, name=''):
            self.service('schedule', name, action=action, now=clock)
            self.assertEqual([(led / 'brightness').read_text().strip() for led in [status, port]],
                             list(expected))

        check('turnoff', '12:00', '01', 'status')
        check('tick', '12:01', '01')
        check('turnoff', '12:05', '10', 'ports')
        check('turnoff', '12:10', '00', 'all')
        check('reload', '12:15', '11')
        check('turnoff', '21:45', '10', 'ports')
        check('tick', '22:00', '00')
        self.assertFalse((self.run / 'led.override').exists())
        check('turnon', '22:15', '11')
        check('start', '22:16', '11', port.name)
        check('tick', '23:00', '11')
        check('tick', '08:00', '11')
        self.assertFalse((self.run / 'led.override').exists())
        check('tick', '22:00', '00')
        check('turnon', '22:30', '11')
        check('reload', '22:30', '00')

    def test_groups(self):
        status = [self.led('green:status', brightness=1), self.led('mt76-phy0', 'phy0tpt', 1)]
        ports = [self.led(name, brightness=1) for name in
                 ('mt7530-0:08:yellow:wan', 'mt7530-0:05:green:lan-2', 'green:lan-3', 'lan4:amber')]
        gate = self.root / 'sys/bus/mdio_bus/devices/mt7530-0:0f'
        gate.mkdir(parents=True)
        mask = gate / 'leds_off'
        mask.write_text('0')
        hw = self.led('mt7530-0:0f:green:lan-1', brightness=1)
        (hw / 'device').symlink_to(gate)
        (self.root / 'rules').touch()
        for case, net in [('1', '0'), ('1', '1'), ('0', '1'), ('1', '0'), ('0', '0')]:
            self.service(True, status=case, ports=net, action='reload')
            self.assertEqual(mask.read_text().strip(), net)
            self.assertEqual((hw / 'brightness').read_text().strip(), '1')
            for group, choice in [(status, case), (ports, net)]:
                for led in group:
                    self.assertEqual((led / 'brightness').read_text().strip(),
                                     '0' if choice == '1' else '1', led.name)
        self.assertIn('phy0tpt', (status[1] / 'trigger').read_text())

    def test_clock_hooks(self):
        base = BOARDS.parents[1]
        script = (base / 'init.d/led-schedule').read_text()
        event = (base / 'hotplug.d/ntp/90-led').read_text()
        # Record procd calls, never run a host init script or change the time.
        script += """
uci() { echo "$MODE"; }
procd_open_instance() { echo open; }
procd_set_param() { echo "$@"; }
procd_close_instance() { echo close; }
procd_add_reload_trigger() { echo "trigger $1"; }
start_service
service_triggers
"""
        hook = 'uci() { echo "$MODE"; }\n' + event.replace('/etc/init.d/led tick', 'echo tick')
        for mode in ['', '1', 'schedule']:
            out = subprocess.check_output(self.shell, input=script, text=True,
                                          env=dict(os.environ, MODE=mode))
            expected = 'trigger system\n'
            if mode == 'schedule':
                expected = 'open\ncommand /etc/init.d/led watch\nrespawn\nclose\n' + expected
            self.assertEqual(out, expected)
            for action in ['step', 'stratum', 'unsync']:
                out = subprocess.check_output(self.shell, input=hook, text=True,
                                              env=dict(os.environ, MODE=mode, ACTION=action))
                self.assertEqual(out, 'tick\n' if action != 'unsync' and mode == 'schedule' else '')
        for second, wait in [('00', '60'), ('08', '52'), ('59', '1')]:
            script = 'extra_command() { :; }\n' + self.isolated_service() + """
tick() { echo tick; }
date() { echo "$SECOND"; }
sleep() { echo "$1"; exit 0; }
watch
"""
            out = subprocess.check_output(self.shell, input=script, text=True,
                                          env=dict(os.environ, SECOND=second), timeout=10)
            self.assertEqual(out.splitlines(), ['tick', wait])

    def board_rules(self, board):
        script = BOARDS.read_text().replace('. /lib/functions/uci-defaults.sh', """
board_name() { echo "$BOARD"; }
board_config_update() { :; }
board_config_flush() { :; }
ucidef_set_led_netdev() { echo "$1 $3 $4 $5"; }
""")
        script = script.replace('/lib/functions/port-leds.sh', str(PORTS))
        data = subprocess.check_output(self.shell, input=script, text=True,
                                       env=dict(os.environ, BOARD='gemtek,' + board))
        (self.root / 'rules').write_text(data)
        return [line.split() for line in data.splitlines()]

    def test_missing_rules(self):
        # A declarative system may have no LED sections. Simulate sysfs
        # dropping the netdev attributes when zero detaches the trigger.
        for board in ('xr1710g', 'xr1710g-ubi', 'w1700k-ubi', 'w1701k-ubi'):
            with self.subTest(board=board):
                rules = self.board_rules(board)
                self.assertEqual(len(rules), 8 if board == 'w1700k-ubi' else 4)
                (self.root / 'rules').write_text('')
                leds = {}
                for _, name, dev, *modes in rules:
                    self.assertEqual(modes, ['link'] if 'green' in name else ['tx', 'rx'])
                    led = self.led(name)
                    leds[led] = (dev, modes)
                    for key in ('link', 'link_1000', 'tx', 'rx'):
                        (led / key).write_text('0')
                for action in ('start', 'turnon'):
                    if action == 'turnon':
                        self.service(False, 'ports', action='turnoff', board=board)
                        for led in leds:
                            (led / 'trigger').write_text('[none]')
                            (led / 'device_name').write_text('')
                            for key in ('link', 'tx', 'rx'):
                                (led / key).write_text('0')
                    self.service(False, action=action, board=board)
                    for led, (dev, modes) in leds.items():
                        self.assertEqual((led / 'trigger').read_text().strip(), 'netdev')
                        self.assertEqual((led / 'device_name').read_text().strip(), dev)
                        for key in ('link', 'link_1000', 'tx', 'rx'):
                            self.assertEqual((led / key).read_text().strip(), str(int(key in modes)))
                green = next(led for led in leds if 'green' in led.name)
                (self.root / 'rules').write_text(f'custom {green.name} other link_1000 rx\n')
                self.service(False, action='reload', board=board)
                self.assertEqual((green / 'device_name').read_text().strip(), 'other')
                self.assertEqual((green / 'link_1000').read_text().strip(), '1')
                self.assertEqual((green / 'link').read_text().strip(), '0')
                for led in leds:
                    for f in led.iterdir():
                        f.unlink()
                    led.rmdir()
                for f in self.run.iterdir():
                    f.unlink()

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
                        led = self.led(f'{dev.name}:{color}:lan-{15-int(addr, 16)+1}')
                        (led / 'device').symlink_to(dev)
        ports = {}
        for _, name, device, *modes in rules:
            if not rtl_c and name.startswith('mt7530-') and board != 'w1701k-ubi':
                continue
            led = self.leds / name
            if not led.exists():
                self.led(name)
            ports[led] = (device, modes)
            for key in ['link', 'link_10', 'link_100', 'link_1000', 'tx', 'rx', *modes]:
                (led / key).write_text('1')
        self.assertEqual(len(ports), 8 if rtl_c else 4)
        self.service(False)
        self.assertTrue(all(not path.read_text() for path in phy_controls))
        for cold in (False, True):
            for led in ports:
                if (led / 'device').exists():
                    (led / 'brightness').write_text('1')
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
                if (led / 'device').exists():
                    self.assertEqual((led / 'trigger').read_text().strip(), 'netdev')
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
