#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run a TEST_PTY build against a fake NCP and a loopback-only Mosquitto."""

import contextlib
import json
import os
from pathlib import Path
import pty
import select
import shlex
import socket
import ssl
import struct
import subprocess
import tempfile
import termios
import time
import unittest
import uuid

COMMAND = shlex.split(os.environ["BLE_TEST_COMMAND"])
DEFAULT = (Path(__file__).resolve().parents[1] / "files/ble_gateway").read_text()
HEADER = "config gateway 'main'\n option enabled '1'\n"
DEVICE = """config device 'desk'
 option name 'Desk'
 option driver 'lywsd03mmc'
 option address '02:00:00:00:00:AB'
 option interval '60'
"""
MI = DEVICE.replace("lywsd03mmc", "mibeacon")
BT = DEVICE.replace("lywsd03mmc", "bthome")
QP = DEVICE.replace("lywsd03mmc", "qingping")
GV = DEVICE.replace("lywsd03mmc", "govee")
TP = DEVICE.replace("lywsd03mmc", "thermopro")
AIR = "16cdfd880eab00000000020104f100be01120409000f0013027d03"
GV_NAME = b"\x09GVH5102_0123".hex()
GV_DATA = "ff0100010103465464"
TP_NAME = b"\x09TP357 (ABCD)".hex()
TP_DATA = "ffc2170127022c"
# Independent AESCCM fixtures, synthetic key bytes 0..15, tag length 4.
MI_TH = "1695fe58595b0501ab000000000279a5707fe3fc401000009f653013"
MI_BAT = "1695fe58595b0502ab000000000227309205100000f8bf19ac"
BT_TH = "16d2fc41a69fad94ceac839201000000bff756c7"
BT_V = "16d2fc41b2a1083a8b6f83020000005b668655"
MAC = bytes.fromhex("ab000000000200")
SECOND = bytes.fromhex("02000000000201")
HANDLE = b"\x07"
SERVICE = bytes.fromhex("31005000")
CHARACTERISTIC = bytes.fromhex("3700")
# BGAPI carries all 128 bits in little endian, including the node.
SERVICE_UUID = uuid.UUID("ebe0ccb0-7a0a-4b0c-8a1a-6ff2997da3a6").bytes[::-1]
VALUE_UUID = uuid.UUID("ebe0ccc1-7a0a-4b0c-8a1a-6ff2997da3a6").bytes[::-1]


def packet(cls, code, data, kind=32):
    return bytes([kind, len(data), cls, code]) + data


def mqtt_frame(stream):
    kind = stream.read(1)[0]
    length = 0
    for shift in (0, 7, 14, 21):
        b = stream.read(1)[0]
        length |= (b & 127) << shift
        if b < 128:
            break
    return kind, stream.read(length)


@contextlib.contextmanager
def subscriber(port):
    with (
        socket.create_connection(("127.0.0.1", port), timeout=3) as sock,
        sock.makefile("rb") as stream,
    ):
        sock.sendall(b"\x10\x11\x00\x04MQTT\x04\x02\x00\x1e\x00\x05check")
        assert mqtt_frame(stream) == (32, b"\x00\x00")
        sock.sendall(b"\x82\x06\x00\x01\x00\x01#\x00")
        assert mqtt_frame(stream) == (144, b"\x00\x01\x00")
        yield stream


def messages(stream, count, retained):
    result = {}
    for _ in range(count):
        flags, data = mqtt_frame(stream)
        assert flags == 0x30 + int(retained)
        size = int.from_bytes(data[:2], "big")
        result[data[2 : 2 + size].decode()] = json.loads(data[2 + size :])
    return result


class Gateway(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.m, self.s = pty.openpty()
        self.addCleanup(os.close, self.m)
        self.addCleanup(os.close, self.s)
        self.orig = termios.tcgetattr(self.s)
        self.options = dict(
            cwd=self.root, env=dict(os.environ, PTY=os.ttyname(self.s), ONCE="1")
        )

    def answer(self, cls, code, data=b"", reply=b"\0\0"):
        expected = packet(cls, code, data)
        self.assertTrue(select.select([self.m], [], [], 4)[0], (cls, code))
        self.assertEqual(os.read(self.m, 100), expected)
        os.write(self.m, packet(cls, code, reply))

    def event(self, cls, code, data):
        os.write(self.m, packet(cls, code, data, 160))

    def hello(self):
        self.answer(1, 0)
        self.answer(1, 27, reply=bytes.fromhex("00000400020001005601") + bytes(8))

    def rpc(self, method):
        return json.loads(
            subprocess.check_output(
                COMMAND + ["call", method], **self.options, timeout=3
            )
        )

    def start(self, config=HEADER + DEVICE):
        (self.root / "ble_gateway").write_text(config)
        self.p = subprocess.Popen(
            COMMAND + ["run"],
            **self.options,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.addCleanup(self.stop)

    def stop(self):
        if self.p.poll() is None:
            self.p.kill()
            self.p.communicate()

    def restored(self):
        self.assertEqual(termios.tcgetattr(self.s), self.orig)
        self.assertFalse(select.select([self.m], [], [], 0)[0])

    def finish(self, status=0):
        out, err = self.p.communicate(timeout=5)
        self.assertEqual(self.p.returncode, status, err)
        self.assertNotIn(b"fixture-only", out + err)
        self.restored()

    def state(self):
        return json.loads((self.root / "state").read_text())["devices"]

    def test_default_and_invalid_config_never_open_uart(self):
        self.start(DEFAULT)
        self.finish()
        result = self.rpc("status")
        self.assertFalse(result["running"])
        self.assertEqual(
            [f["key"] for f in result["drivers"]["lywsd03mmc"]["fields"]],
            ["temperature", "humidity", "battery_mv"],
        )
        for invalid in (
            HEADER,
            HEADER + DEVICE.replace("60", "59"),
            *(HEADER + dev + " option bindkey_file '1'\n" for dev in (QP, GV, TP)),
            HEADER + DEVICE.replace("AB", "GG"),
            HEADER + DEVICE.replace("lywsd03mmc", "unknown"),
            HEADER + DEVICE + DEVICE.replace("desk", "other"),
            HEADER + " option topic 'home/#'\n" + DEVICE,
            HEADER + " option discovery '1'\n" + DEVICE,
            HEADER + " option ca_file '1'\n" + DEVICE,
            HEADER + " option host 'localhost'\n option tls '0'\n option ca_file '1'\n" + DEVICE,
        ):
            self.start(invalid)
            self.finish(1)

    def test_scan_is_passive_exclusive_and_expires(self):
        self.assertEqual(self.rpc("scan")["result"], "started")
        self.hello()
        self.answer(5, 6, bytes.fromhex("0010001000"))
        self.answer(5, 3, b"\x01\x02")
        self.assertEqual(self.rpc("scan")["result"], "busy")
        for addr, ad in [
            (MAC, "081695fe58505b0501"),
            (MAC, "081695fe58505b0501"),
            (SECOND, "081695fe5850890401"),
            (SECOND, "091695fe"),
        ]:
            data = bytes.fromhex(ad)
            self.event(
                5,
                1,
                b"\0"
                + addr
                + bytes(5)
                + b"\xc8"
                + bytes(3)
                + bytes([len(data)])
                + data,
            )
        self.answer(5, 5)
        for _ in range(50):
            result = self.rpc("status").get("scan")
            if result:
                break
            time.sleep(0.03)
        self.assertEqual(
            list(result["found"].values()),
            [
                dict(
                    address="02:00:00:00:00:AB",
                    address_type="public",
                    driver="mibeacon",
                    model="LYWSD03MMC",
                    encrypted=True,
                    rssi=-56,
                )
            ],
        )
        self.restored()
        result["at"] -= 121
        (self.root / "scan").write_text(json.dumps(result))
        self.assertNotIn("scan", self.rpc("status"))

    def begin_scan(self):
        self.hello()
        self.answer(5, 6, bytes.fromhex("0010001000"))
        self.answer(5, 3, b"\x01\x02")

    def advertise(self, raw, addr=MAC, kind=1):
        self.report(raw, addr=addr, kind=kind)

    def report(self, *parts, addr=MAC, kind=1, tail=b""):
        data = b"".join(bytes([len(ad)]) + ad for ad in map(bytes.fromhex, parts)) + tail
        prefix = bytearray({0: 18, 1: 17, 2: 26}[kind])
        prefix[1:8] = addr
        prefix[13 if kind == 1 else 9] = 200
        self.event(5, kind, prefix + bytes([len(data)]) + data)

    def key(self):
        f = self.root / "ble-gateway.0200000000ab_p.key"
        f.write_text(bytes(range(16)).hex() + "\n")
        f.chmod(0o600)
        return f

    def test_mibeacon_and_bthome_one_window(self):
        self.key()
        second = (
            DEVICE.replace("desk", "other")
            .replace("AB", "02")
            .replace("lywsd03mmc", "bthome")
        )
        self.start(HEADER + MI + second + " option address_type 'random'\n")
        self.begin_scan()
        self.assertEqual(self.rpc("scan")["result"], "started")
        self.advertise(MI_TH, kind=0)
        self.advertise(MI_TH)
        self.advertise(MI_BAT)
        self.advertise(MI_TH)
        self.advertise("16d2fc40000a020000", MAC)
        self.advertise("16d2fc40000a020000", SECOND[:6] + b"\x00")
        for _ in range(2):
            self.advertise(
                "16d2fc40000a02c2fe02100903c01204138a01053930000ca50b1501", SECOND, 2
            )
        self.answer(5, 5)
        self.finish()
        a, b = self.state()
        self.assertEqual((a["reports"], a["accepted"], a["duplicates"]), (4, 2, 2))
        self.assertEqual(a["last_sample"]["temperature"], -6.1)
        self.assertEqual(a["last_sample"]["humidity"], 47.5)
        self.assertEqual(a["last_sample"]["battery"], 84)
        self.assertNotIn("battery_mv", a["last_sample"])
        self.assertEqual((b["reports"], b["accepted"], b["duplicates"]), (2, 1, 1))
        for k, v in dict(
            temperature=-3.18,
            temperature_aux=23.2,
            humidity=48,
            pressure=1008.83,
            illuminance=123.45,
            battery_mv=2981,
            battery_low=1,
        ).items():
            self.assertEqual(b["last_sample"][k], v)
        self.assertNotIn(
            bytes(range(16)).hex(), str(self.state()) + str(self.rpc("status"))
        )

    def test_xiaomi_models_authenticated(self):
        self.key()
        for model, ad, expected in (
            ("LYWSD02MMC", "1695fe5859e41601ab00000000025a61d4aa01000020d01e0f", {"humidity": 43}),
            ("LYWSD02MMC", "1695fe5859422502ab0000000002b8fa92e045d7740100004fea17dc", {"temperature": 26.1}),
            ("MJWSD06MMC", "1695fe5859b55503ab00000000025d8131e09adf4e010000db34eb3d", {"temperature": -3.4}),
            ("MJWSD06MMC", "1695fe5859ea5b04ab000000000266cb34f7010000c89bf774", {"humidity": 35}),
        ):
            with self.subTest(model=model):
                self.start(HEADER + MI)
                self.begin_scan()
                self.advertise(ad[:-2] + "ff")
                self.advertise(ad)
                self.advertise(ad)
                self.answer(5, 5)
                self.finish()
                d = self.state()[0]
                self.assertEqual((d["model"], d["accepted"], d["duplicates"]), (model, 1, 1))
                self.assertEqual(d["encrypted"], 3)
                for k, value in expected.items():
                    self.assertEqual(d["last_sample"][k], value)

    def test_qingping_models_and_tlv(self):
        for pid, model in (("07", "CGG1"), ("4f", "CGG3"), ("0c", "CGD1"), ("10", "CGDK2"),
                           ("09", "CGP1W"), ("18", "CGP23W"), ("33", "CGP22C"), ("24", "CGDN1")):
            with self.subTest(model=model):
                self.start(HEADER + QP)
                self.begin_scan()
                mac = "000000000000" if pid == "10" else "ab0000000002"
                ad = "16cdfd88" + pid + mac + "0104dfff2c020201470f0107"
                self.advertise(ad)
                self.advertise(ad)
                self.answer(5, 5)
                self.finish()
                d = self.state()[0]
                self.assertEqual((d["model"], d["accepted"], d["duplicates"]), (model, 1, 1))
                self.assertEqual(d["last_sample"]["temperature"], -3.3)
                self.assertEqual(d["last_sample"]["humidity"], 55.6)
                self.assertEqual(d["last_sample"]["battery"], 71)

    def test_qingping_split_co2(self):
        self.start(HEADER + QP)
        self.begin_scan()
        prefix = "16cdfd085dab0000000002"
        self.advertise(prefix + "13027d0302016418022201")
        self.advertise(prefix + "01040d010e0202016418022201")
        self.answer(5, 5)
        self.finish()
        d = self.state()[0]
        self.assertEqual(d["accepted"], 2)
        self.assertEqual(d["last_sample"]["co2"], 893)
        self.assertEqual(d["last_sample"]["temperature"], 26.9)
        self.assertEqual(d["last_sample"]["humidity"], 52.6)

    def test_qingping_model_and_fields(self):
        self.start(HEADER + QP)
        self.begin_scan()
        prefix = "16cdfd8809ab0000000002"
        self.advertise(prefix + "070272260904000001000201ff")
        self.advertise(AIR)
        self.answer(5, 5)
        self.finish()
        d = self.state()[0]
        self.assertEqual((d["model"], d["accepted"], d["error"]), ("CGP1W", 1, "model"))
        self.assertEqual(d["last_sample"]["pressure"], 984.2)
        self.assertEqual(d["last_sample"]["illuminance"], 65536)
        self.assertNotIn("battery", d["last_sample"])
        self.assertNotIn("co2", d["last_sample"])

    def test_manufacturer_reports(self):
        for dev, name, data, model, temperature, humidity, battery in (
            (GV, GV_NAME, GV_DATA, "H5102", 21.4, 61.2, 100),
            (GV, b"\x09GVH5100_ABCD".hex(), GV_DATA, "H5100", 21.4, 61.2, 100),
            (GV, b"\x09GVH5075_FF00".hex(), "ff88ec0081c2896400", "H5075", -11.5, 33.7, 100),
            (TP, TP_NAME, TP_DATA, "TP357", 27.9, 39, 100),
            (TP, b"\x09TP359 (FEDC)".hex(), "ffc2d5ff39012c", "TP359", -4.3, 57, 50),
        ):
            with self.subTest(model=model):
                self.start(HEADER + dev)
                self.begin_scan()
                self.assertEqual(self.rpc("scan")["result"], "started")
                uuids = ["0388ec"] if dev == GV else []
                self.report(data, *uuids, name, kind=2)
                self.report(name, *uuids, data)
                self.answer(5, 5)
                self.finish()
                d = self.state()[0]
                self.assertEqual((d["model"], d["accepted"]), (model, 2))
                sample = d["last_sample"]
                self.assertEqual((sample["temperature"], sample["humidity"], sample["battery"]),
                                 (temperature, humidity, battery))
                found, = self.rpc("status")["scan"]["found"].values()
                self.assertEqual(found["model"], model)
                self.assertFalse(found["encrypted"])

    def test_reject_partial_ambiguous_or_invalid_reports(self):
        for dev in (GV, TP, QP):
            with self.subTest(device=dev):
                self.start(HEADER + dev)
                self.begin_scan()
                self.report(GV_NAME, "0388ec")
                self.report("0388ec", GV_DATA)
                self.report(GV_NAME, "0388ec", GV_DATA, GV_DATA)
                self.report("0388ec", GV_DATA, GV_NAME, GV_NAME)
                self.report(GV_NAME, "0388ec", GV_DATA[:-2] + "e4")
                self.report(GV_NAME, "030000", GV_DATA)
                self.report("0388ec", b"\x09GVH5106_0123".hex(), GV_DATA)
                self.report(TP_NAME, TP_DATA, tail=b"\x03\xff")
                self.report(TP_NAME, TP_DATA, addr=SECOND)
                self.report(TP_NAME, "ffc2170165022c")
                self.report(b"\x09TP357S (ABC)".hex(), TP_DATA)
                self.report(b"\x09TP357 (????)".hex(), TP_DATA)
                self.report(b"\x09GVH5102_ZZZZ".hex(), "0388ec", GV_DATA)
                self.advertise(AIR + "0f01010f0102")
                self.advertise(AIR[:-2])
                self.advertise(AIR + "13020100")
                self.advertise("16cdfd0807ac00000000020104f100be01")
                self.advertise("16cdfd0807ab00000000020104f100be01020165")
                self.advertise("16cdfd085dab000000000218022201")
                self.answer(5, 5)
                self.finish()
                d = self.state()[0]
                self.assertEqual(d["accepted"], 0)
                self.assertNotIn("last_sample", d)

    def test_bthome_authenticated_split_and_repeat(self):
        self.key()
        self.start(HEADER + BT + " option bindkey_file '1'\n")
        self.begin_scan()
        self.advertise(BT_TH)
        self.advertise(BT_V)
        self.advertise(BT_TH)
        self.answer(5, 5)
        self.finish()
        d = self.state()[0]
        self.assertEqual((d["accepted"], d["duplicates"]), (2, 1))
        for k, v in dict(
            temperature=-3.18, humidity=48, battery=70, battery_mv=2981
        ).items():
            self.assertEqual(d["last_sample"][k], v)

    def test_passive_fail_closed(self):
        for dev, packet, problem in [
            (MI, MI_TH, "key_file"),
            (MI, MI_TH[:-2] + "12", "authentication"),
            (MI, "1695fe50595b0501ab00000000020d1004c3ffdb01", "plaintext_rejected"),
            (MI, MI_TH.replace("ab00", "ac00"), "address"),
            (BT, BT_TH, "key_required"),
            (BT + " option bindkey_file '1'\n", "16d2fc400164", "plaintext_rejected"),
            (BT + " option bindkey_file '1'\n", BT_TH[:-2] + "00", "authentication"),
            (BT, "16d2fc4002c2fe03", "unsupported_data"),
            (BT, "16d2fc400165", "unsupported_data"),
        ]:
            with self.subTest(problem=problem):
                if problem != "key_file":
                    self.key()
                self.start(HEADER + dev)
                self.begin_scan()
                self.advertise(packet)
                self.answer(5, 5)
                self.finish()
                d = self.state()[0]
                self.assertEqual(d["error"], problem)
                self.assertEqual(d["accepted"], 0)
                self.assertNotIn("last_sample", d)

    def test_mibeacon_identification_preserves_diagnostics(self):
        identity = "1695fe10595b0500ab0000000002"
        for case in ("no_objects", "key_file", "authentication"):
            with self.subTest(case=case):
                if case == "authentication":
                    self.key().write_text("ab" * 16)
                self.start(HEADER + MI)
                self.begin_scan()
                self.assertEqual(self.rpc("scan")["result"], "started")
                self.advertise(identity)
                if case != "no_objects":
                    self.advertise(MI_TH)
                self.advertise(identity)
                self.answer(5, 5)
                self.finish()
                d = self.state()[0]
                self.assertEqual(d["error"], case)
                self.assertEqual(d["accepted"], 0)
                self.assertNotIn("last_sample", d)
                found = self.rpc("status")["scan"]["found"]
                self.assertEqual(
                    next(iter(found.values()))["encrypted"], case != "no_objects"
                )

    def test_scan_stop_with_trailing_split_report(self):
        # The MG21 may start an event immediately after its stop response.
        del self.options["env"]["ONCE"]
        self.key()
        self.start(HEADER + MI)
        self.begin_scan()
        self.assertTrue(select.select([self.m], [], [], 4)[0])
        self.assertEqual(os.read(self.m, 100), packet(5, 5, b""))
        ad = bytes.fromhex(MI_TH)
        data = b"\0" + MAC + bytes(9) + bytes([len(ad) + 1, len(ad)]) + ad
        event = packet(5, 1, data, 160)
        os.write(self.m, packet(5, 5, b"\0\0") + event[:2])
        time.sleep(0.015)
        os.write(self.m, event[2:])
        self.begin_scan()
        d = self.state()[0]
        self.assertEqual(d["accepted"], 1)
        self.assertEqual(d["last_sample"]["temperature"], -6.1)
        self.assertNotIn("error", d)
        self.p.terminate()
        self.answer(5, 5)
        self.finish()

    def test_passive_handshake_failure_and_recovery(self):
        del self.options["env"]["ONCE"]
        self.key()
        self.start(HEADER + MI)
        self.answer(1, 0, reply=b"\x01\x00")
        self.begin_scan()
        d = self.state()[0]
        self.assertEqual(d["error"], "bgapi")
        self.assertNotIn("last_sample", d)
        self.advertise(MI_TH)
        self.answer(5, 5)
        self.begin_scan()
        d = self.state()[0]
        self.assertEqual(d["accepted"], 1)
        self.assertNotIn("error", d)
        self.p.terminate()
        self.answer(5, 5)
        self.finish()

    def test_passive_field_expiry_is_independent(self):
        del self.options["env"]["ONCE"]
        self.key()
        self.start(HEADER + MI)
        self.begin_scan()
        self.advertise(MI_TH)
        self.answer(5, 5)
        self.begin_scan()
        self.advertise(MI_BAT)
        self.advertise(MI_TH)
        self.answer(5, 5)
        self.begin_scan()
        state = json.loads((self.root / "state").read_text())
        d = state["devices"][0]
        self.assertEqual((d["accepted"], d["duplicates"]), (2, 1))
        self.assertNotIn("temperature", d["last_sample"])
        d["readings"]["temperature"]["at"] -= 181000
        (self.root / "state").write_text(json.dumps(state))
        d = self.rpc("status")["devices"][0]
        self.assertEqual(d["status"], "online")
        self.assertTrue(d["readings"]["temperature"]["expired"])
        self.assertNotIn("expired", d["readings"]["battery"])
        self.p.terminate()
        self.answer(5, 5)
        self.finish()

    def test_key_permissions_and_malformed_key(self):
        for case in ("mode", "size", "hex", "symlink"):
            with self.subTest(case=case):
                f = self.key()
                if case == "mode":
                    f.chmod(0o644)
                elif case == "symlink":
                    f.rename(self.root / "other")
                    f.symlink_to(self.root / "other")
                else:
                    f.write_text("z" * 32 if case == "hex" else "0" * 31)
                self.start(HEADER + MI)
                self.begin_scan()
                self.advertise(MI_TH)
                self.answer(5, 5)
                self.finish()
                self.assertEqual(self.state()[0]["error"], "key_file")

    def test_mixed_mode_only_connects_explicit_gatt(self):
        self.start(
            HEADER
            + MI
            + DEVICE.replace("desk", "gatt").replace("AB", "02")
            + " option address_type 'random'\n"
        )
        self.begin_scan()
        self.advertise(MI_TH)
        self.answer(5, 5)
        self.reading(SECOND)
        self.finish()
        a, b = self.state()
        self.assertEqual(a["error"], "key_file")
        self.assertEqual(b["status"], "online")

    def reading(self, addr=MAC, case="ok"):
        self.hello()
        if case == "denied":
            self.answer(6, 4, addr + b"\x01", b"\x0f\0\xff")
            return
        self.answer(6, 4, addr + b"\x01", bytes(2) + HANDLE)
        self.event(
            6, 0, (SECOND if case == "peer" else addr) + b"\x01" + HANDLE + b"\xff\xff"
        )
        if case != "peer":
            self.answer(9, 2, HANDLE + b"\x10" + SERVICE_UUID)
            if case == "lost":
                self.event(6, 1, b"\x13\x10" + HANDLE)
                return
            self.event(
                9,
                1,
                HANDLE
                + SERVICE
                + b"\x10"
                + (VALUE_UUID if case == "uuid" else SERVICE_UUID),
            )
            self.event(9, 6, HANDLE + bytes(2))
            if case != "uuid":
                self.answer(9, 4, HANDLE + SERVICE + b"\x10" + VALUE_UUID)
                self.event(9, 2, HANDLE + CHARACTERISTIC + b"\x10\x10" + VALUE_UUID)
                self.event(9, 6, HANDLE + bytes(2))
                self.answer(9, 5, HANDLE + CHARACTERISTIC + b"\1")
                value = struct.pack(
                    "<hBH", -318, 102 if case == "invalid" else 48, 2981
                )
                self.event(
                    9, 4, HANDLE + CHARACTERISTIC + bytes.fromhex("1b000005") + value
                )
                self.event(9, 6, HANDLE + bytes(2))
                self.answer(9, 5, HANDLE + CHARACTERISTIC + b"\0")
                self.event(9, 6, HANDLE + bytes(2))
        self.answer(6, 5, HANDLE)
        self.event(6, 1, b"\x16\x10" + HANDLE)

    def test_errors_never_publish(self):
        for case in ("peer", "denied", "uuid", "lost", "invalid"):
            with self.subTest(case=case):
                self.start()
                self.reading(case=case)
                self.finish()
                (item,) = self.state()
                self.assertEqual(item["status"], "offline")
                self.assertNotIn("last_sample", item)

    def test_two_devices_and_status(self):
        self.start(
            HEADER
            + DEVICE
            + DEVICE.replace("desk", "shelf").replace("AB", "02")
            + " option address_type 'random'\n"
        )
        self.reading(case="lost")
        self.hello_pending()
        self.assertEqual(self.rpc("scan")["result"], "busy")
        state = self.rpc("status")
        self.assertTrue(state["running"])
        self.assertEqual(state["devices"][0]["status"], "offline")
        self.reading(SECOND)
        self.finish()
        first, second = self.state()
        self.assertEqual(first["error"], "service")
        self.assertEqual(second["id"], "020000000002_r")
        self.assertEqual(second["mqtt"], "disabled")
        self.assertEqual(second["last_sample"]["temperature"], -3.18)

    def hello_pending(self):
        self.assertTrue(select.select([self.m], [], [], 3)[0])

    def test_broker_unavailable_and_unsafe_password_file(self):
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            config = (
                HEADER
                + " option host '127.0.0.1'\n option port '%s'\n"
                % closed.getsockname()[1]
            )
            self.start(config + DEVICE)
            self.reading()
            self.finish()
            self.assertEqual(self.state()[0]["mqtt"], "transport")
            pw = self.root / "mqtt.password"
            pw.write_text("fixture-only")
            pw.chmod(0o644)
            self.start(
                config
                + " option username 'sensor'\n option password_file '1'\n"
                + DEVICE
            )
            self.reading()
            self.finish()
            self.assertEqual(self.state()[0]["mqtt"], "credentials")

    def test_broker_private_ca_and_ip(self):
        def certificate(ip, name):
            subprocess.run(
                ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
                 "ec_paramgen_curve:P-256", "-nodes", "-days", "1", "-subj",
                 "/CN=broker", "-addext", f"subjectAltName=IP:{ip}",
                 "-keyout", name + ".key", "-out", name + ".crt"],
                cwd=self.root, check=True, stderr=subprocess.PIPE,
            )

        certificate("127.0.0.1", "broker")
        certificate("127.0.0.2", "other")
        ca = self.root / "mqtt.ca.crt"
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.settimeout(4)
            server.listen()
            config = (
                HEADER + f" option host '127.0.0.1'\n option port '{server.getsockname()[1]}'\n"
                " option ca_file '1'\n" + DEVICE
            )
            self.start(config)
            self.reading()
            self.finish()
            self.assertEqual(self.state()[0]["mqtt"], "tls")
            for cert, trusted, ok in (
                ("broker", "other", False),
                ("other", "other", False),
                ("broker", "broker", True),
            ):
                with self.subTest(cert=cert, trusted=trusted):
                    ca.write_bytes((self.root / (trusted + ".crt")).read_bytes())
                    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    tls.load_cert_chain(self.root / (cert + ".crt"), self.root / (cert + ".key"))
                    self.start(config)
                    self.reading()
                    conn, _ = server.accept()
                    with conn:
                        conn.settimeout(3)
                        if not ok:
                            with self.assertRaises(ssl.SSLError):
                                tls.wrap_socket(conn, server_side=True)
                        else:
                            with tls.wrap_socket(conn, server_side=True) as sock, sock.makefile("rb") as stream:
                                self.assertEqual(mqtt_frame(stream)[0], 0x10)
                                sock.sendall(b"\x20\x02\0\0")
                                kind, data = mqtt_frame(stream)
                                self.assertEqual(kind, 0x32)
                                mid = 2 + int.from_bytes(data[:2], "big")
                                self.assertEqual(data[2:mid], b"ble/0200000000ab_p/state")
                                sock.sendall(b"\x40\x02" + data[mid : mid + 2])
                    self.finish()
                    self.assertEqual(self.state()[0]["mqtt"], "ok" if ok else "transport")

    def test_real_mqtt_and_discovery(self):
        with socket.socket() as temp:
            temp.bind(("127.0.0.1", 0))
            port = temp.getsockname()[1]
        conf = self.root / "broker.conf"
        conf.write_text(
            f"listener {port} 127.0.0.1\nallow_anonymous true\npersistence false\n"
        )
        server = subprocess.Popen(
            [os.getenv("MOSQUITTO", "mosquitto"), "-c", str(conf)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.02)
            pw = self.root / "mqtt.password"
            pw.write_text("fixture-only\n")
            pw.chmod(0o600)
            config = (
                HEADER
                + f""" option host '127.0.0.1'
 option port '{port}'
 option username 'sensor'
 option password_file '1'
 option tls '0'
 option discovery '1'
"""
            )
            with subscriber(port) as stream:
                self.start(config + DEVICE)
                self.reading()
                self.finish()
                (item,) = self.state()
                self.assertEqual(item["mqtt"], "ok")
                live = messages(stream, 4, False)
                topic = "ble/0200000000ab_p/state"
                self.assertEqual(live.pop(topic), item["last_sample"])
                self.assertEqual(item["last_sample"]["humidity"], 48)
                self.assertEqual(item["last_sample"]["battery_mv"], 2981)
                self.assertNotIn("fixture-only", str(live) + str(item))
            with subscriber(port) as stream:
                retained = messages(stream, 3, True)
                self.assertEqual(retained, live)
                self.assertEqual(
                    {v["device_class"] for v in live.values()},
                    {"temperature", "humidity", "voltage"},
                )
                for v in live.values():
                    self.assertEqual(v["state_topic"], topic)
                    self.assertEqual(v["expire_after"], 180)
            with subscriber(port) as stream:
                self.assertEqual(messages(stream, 3, True), live)
                self.key()
                self.start(config + MI)
                self.begin_scan()
                self.advertise(MI_TH)
                self.answer(5, 5)
                self.finish()
                self.assertEqual(self.state()[0]["mqtt"], "ok")
                data = messages(stream, 5, False)
                self.assertEqual(data[topic], self.state()[0]["last_sample"])
                for field in ("temperature", "humidity"):
                    cfg = data[
                        f"homeassistant/sensor/ble_0200000000ab_p_{field}/config"
                    ]
                    self.assertEqual(cfg["state_topic"], topic + "/" + field)
                    self.assertEqual(data[cfg["state_topic"]], data[topic][field])
                self.assertNotIn("battery", data[topic])
                self.start(config + QP)
                self.begin_scan()
                self.advertise(AIR)
                self.answer(5, 5)
                self.finish()
                data = messages(stream, 11, False)
                for field, cls, unit, val in (
                    ("co2", "carbon_dioxide", "ppm", 893),
                    ("pm25", "pm25", "µg/m³", 9),
                    ("pm10", "pm10", "µg/m³", 15),
                ):
                    cfg = data[f"homeassistant/sensor/ble_0200000000ab_p_{field}/config"]
                    self.assertEqual((cfg["device_class"], cfg["unit_of_measurement"]), (cls, unit))
                    self.assertEqual(cfg["device"]["model"], "CGDN1")
                    self.assertEqual(data[cfg["state_topic"]], val)
                    self.assertEqual(data[topic][field], val)
        finally:
            server.terminate()
            server.wait(timeout=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
