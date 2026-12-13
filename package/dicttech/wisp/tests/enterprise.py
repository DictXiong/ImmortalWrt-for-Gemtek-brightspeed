#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise WISP credentials through UCI, service data and the actual STA writer."""
import argparse
from base64 import b64encode
import json
from pathlib import Path
import shlex
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent


def render(ucode, modules, profile):
    with tempfile.TemporaryDirectory(prefix="wisp-enterprise-") as tmp:
        root = Path(tmp).resolve()
        for name in ["etc/config", "tmp/.uci", "var/run/wisp", "wisp", "wifi"]:
            (root / name).mkdir(parents=True)
        for section, items in {"wisp": ["catalog", "link", "policy", "eap"],
                               "wifi": ["common", "iface", "netifd", "supplicant"]}.items():
            for item in items:
                name = f"{section}/{item}.uc"
                code = (modules[section] / f"{item}.uc").read_text()
                if item == "common":
                    start = code.index("export function wiphy_info(")
                    end = code.index("export function wiphy_band(")
                    code = (code[:start] + "export function wiphy_info(phy) { return phy; }\n" + code[end:])
                    code = code.replace("libubus.connect()", "null")
                if item == "supplicant":
                    # Unprivileged CI need not have OpenWrt's network group.
                    code = code.replace("fs.chown(file_name, 0, 'network')", "true")
                if item in ("catalog", "link", "supplicant"):
                    for prefix in ["/etc/config", "/tmp/.uci", "/var/run/"]:
                        code = code.replace(prefix, str(root) + prefix)
                (root / name).write_text(code)
        process = subprocess.run(shlex.split(ucode) + ["-L", str(root), str(HERE / "enterprise.uc")],
                                 input=json.dumps(profile), cwd=root, text=True, capture_output=True, timeout=25)
        if process.returncode or process.stderr:
            raise RuntimeError(process.stderr or "Enterprise profile rendering failed")
        return process.stdout


def source_modules(root=None):
    if root:
        return {name: root / name for name in ["wisp", "wifi"]}
    packages = HERE.parents[2]
    return {"wisp": HERE.parent / "files/usr/share/ucode/wisp",
            "wifi": packages / "network/config/wifi-scripts/files-ucode/usr/share/ucode/wifi"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ucode", default="ucode")
    parser.add_argument("--modules", type=Path)
    args = parser.parse_args()
    modules = source_modules(args.modules)
    # Only container/encoding checks here. Real trust decisions are made by TLS.
    pem = b"-----BEGIN CERTIFICATE-----\n" + b"A" * 80 + b"\n-----END CERTIFICATE-----\n"
    der = bytes([0x30, 0x3e]) + bytes(62)
    common = {"identity": 'test "account" #', "anonymous_identity": "outer@example.invalid",
              "ca_cert": "system", "domain_match": "auth.example.invalid"}
    for method, phase2, security in [("peap", "MSCHAPV2", "wpa2"), ("ttls", "MSCHAPV2", "wpa3"),
                                     ("ttls", "PAP", "wpa3-mixed"), ("ttls", "EAP-MSCHAPV2", "wpa2"),
                                     ("tls", None, "wpa3")]:
        auth = dict(common, eap_type=method)
        if phase2:
            auth.update(auth=phase2, password='sample # " quoted \\')
        else:
            auth.update(ca_cert=b64encode(pem).decode(), client_cert=b64encode(der).decode(),
                        private_key=b64encode(der).decode(), private_key_passwd="sample passphrase")
        bands = ["5g", "6g"] if security == "wpa3" else ["5g"]
        body = render(args.ucode, modules, dict(ssid="sample", encryption=security, eap=auth,
                                                bands=bands, mlo=len(bands) == 2))
        lines = [line.strip() for line in body.splitlines()]
        assert "eap=" + method.upper() in lines
        assert 'domain_match="auth.example.invalid"' in lines
        akm = next(line.split("=", 1)[1] for line in lines if line.startswith("key_mgmt="))
        if security == "wpa2":
            assert akm == "WPA-EAP"
        if security == "wpa3":
            assert "ieee80211w=2" in lines and "key_mgmt=WPA-EAP-SHA256" in lines
        if security == "wpa3-mixed":
            assert "ieee80211w=1" in lines and set(akm.split()) == {"WPA-EAP", "WPA-EAP-SHA256"}
        assert "psk=" not in body and "sae_password=" not in body
        for field in ["identity", "anonymous_identity", "password", "private_key_passwd"]:
            if field in auth:
                assert field + "=" + auth[field].encode().hex() in lines
        if phase2:
            expected = "autheap=MSCHAPV2" if phase2.startswith("EAP-") else "auth=" + phase2
            assert f'phase2="{expected}"' in lines
            assert 'ca_cert="/etc/ssl/certs/ca-certificates.crt"' in lines
        else:
            assert "phase2=" not in body
            for field, binary in [("ca_cert", pem + b"\0"), ("client_cert", der), ("private_key", der)]:
                assert f'{field}="blob://wisp-{field}"' in lines
                start = lines.index("blob-base64-wisp-" + field + "={") + 1
                assert "".join(lines[start:lines.index("}", start)]) == b64encode(binary).decode()
        # Exercise the real writer twice. No transport-only flag can leak
        # into the supplicant or suppress client authentication.
        unverified = {k: v for k, v in auth.items() if k not in ("ca_cert", "domain_match", "anonymous_identity")}
        unverified["verify_server"] = False
        minimal = render(args.ucode, modules, dict(ssid="sample", encryption=security, eap=unverified, bands=bands))
        settings = [line.strip() for line in minimal.splitlines()]
        assert not any(k in minimal for k in ("ca_cert", "domain_match", "verify_server", "anonymous_identity"))
        assert "eap=" + method.upper() in settings
        assert "identity=" + common["identity"].encode().hex() in settings
        if phase2:
            assert f'phase2="{expected}"' in settings
            assert "password=" + auth["password"].encode().hex() in settings
        else:
            assert 'client_cert="blob://wisp-client_cert"' in settings
            assert 'private_key="blob://wisp-private_key"' in settings
            assert "private_key_passwd=" + auth["private_key_passwd"].encode().hex() in settings
    print("PASS WISP enterprise credential handoff and network settings (5 profiles, 2 trust modes each)")


if __name__ == "__main__":
    main()
