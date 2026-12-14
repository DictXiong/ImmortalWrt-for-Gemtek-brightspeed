#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Optional offline integration test. Only the VM creates interfaces or loads
# modules. Requires a trusted virgin ARM64 rootfs and matching virt kernel/modules.
set -euo pipefail
umask 077
if [[ $# != 3 ]]; then
	echo "usage: $0 EXTRACTED_ROOTFS KERNEL_IMAGE MODULE_TREE/lib/modules/RELEASE" >&2
	exit 2
fi
root=$(realpath "$1")
kernel=$(realpath "$2")
mods=$(realpath "$3")
here=$(dirname "$(realpath "$0")")
[[ $root != / && -f $root/usr/libexec/wisp.uc && ! -e $root/etc/config/wisp ]]
[[ $mods == */lib/modules/* && -s $mods/modules.dep && -f $kernel ]]
work=$(realpath "$(mktemp -d)")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
mkdir -p guest/{lab/www,dev,sys,proc,run,tmp}
cp -a "$root"/{etc,lib,usr,sbin,bin,var,www} guest/
cp "$here/enterprise-guest.sh" guest/init
chmod 755 guest/init
cd guest/lab
for mod in ccm cmac mac80211_hwsim; do
	modprobe -d "$(dirname "$(dirname "$(dirname "$mods")")")" -S "$(basename "$mods")" --show-depends "$mod"
done | awk '$1 == "insmod" && !seen[$2]++ { print $2 }' | while read -r module; do
	name=$(basename "$module")
	case "$name" in
		*.ko.xz) xz -dc "$module" >"${name%.xz}" ;;
		*.ko.zst) zstd -dc "$module" >"${name%.zst}" ;;
		*.ko) cp "$module" . ;;
		*) exit 2 ;;
	esac
	echo "/lab/${name%%.ko*}.ko"
done >modules

# Ephemeral CA and user. The test CA is absent from the system bundle.
openssl rand -hex 14 >login
openssl rand -hex 18 >pin
openssl rand -hex 16 >wifi
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 -days 1 \
	-subj '/CN=WISP test CA' -keyout ca.key -out ca.pem -addext basicConstraints=critical,CA:TRUE
for role in server client; do
	echo "basicConstraints=CA:FALSE" >extensions
	echo "extendedKeyUsage=${role}Auth" >>extensions
	echo "subjectAltName=DNS:$role.example.invalid" >>extensions
	openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$role.key" \
		-subj "/CN=$role.example.invalid" -out request.csr
	openssl x509 -req -days 1 -in request.csr -CA ca.pem -CAkey ca.key -CAcreateserial \
		-out "$role.pem" -extfile extensions
done
openssl x509 -in ca.pem -outform DER -out ca.der
openssl x509 -in client.pem -outform DER -out client.der
openssl pkey -in client.key -outform DER -out client-key.der
openssl pkcs8 -topk8 -in client.key -v2 aes-256-cbc -passout file:pin -out encrypted.key
printf '* PEAP,TTLS,TLS\n"tester" MSCHAPV2,TTLS-MSCHAPV2,TTLS-PAP "%s" [2]\n' "$(cat login)" >users
login_hash=$(openssl passwd -6 -stdin <login)
cat >../etc/config/rpcd <<EOF
config rpcd
	option socket /var/run/ubus/ubus.sock
config login
	option username 'fixture'
	option password '$login_hash'
	list read 'luci-app-wisp'
	list write 'luci-app-wisp'
config login
	option username 'operator'
	option password '$login_hash'
	list read 'luci-app-wisp'
	list write 'luci-app-wisp'
	list write 'luci-app-wisp-secrets'
config login
	option username 'root'
	option password '$login_hash'
	list read '*'
	list write '*'
EOF
printf '{"username":"fixture","password":"%s"}' "$(cat login)" >session.json
python3 - <<'PY'
import base64
import json
from pathlib import Path


def file(name, full=False):
    raw = Path(name).read_bytes()
    return base64.b64encode(raw.ljust(12288, b'\n') if full else raw).decode()


inner = {'ttls': 'MSCHAPV2', 'ttls-pap': 'PAP', 'ttls-eap': 'EAP-MSCHAPV2'}
for case in ['peap', *inner, 'tls', 'tls-der', 'wrong-name', 'wrong-password', 'untrusted', 'invalid-ca']:
    security = {'ttls': 'wpa3-mixed', 'tls': 'wpa3'}.get(case, 'wpa2')
    auth = dict(identity='tester', anonymous_identity='anonymous', ca_cert=file('ca.pem'),
                domain_match='server.example.invalid')
    if case == 'tls':
        auth.update(eap_type='tls', ca_cert=file('ca.pem', True), client_cert=file('client.pem', True),
                    private_key=file('encrypted.key', True), private_key_passwd=Path('pin').read_text().strip())
    elif case == 'tls-der':
        auth.update(eap_type='tls', ca_cert=file('ca.der'), client_cert=file('client.der'),
                    private_key=file('client-key.der'))
    else:
        auth.update(eap_type='ttls' if case in inner else 'peap', auth=inner.get(case, 'MSCHAPV2'),
                    password=Path('login').read_text().strip())
    if case == 'wrong-name':
        auth['domain_match'] = 'wrong.example.invalid'
    if case == 'wrong-password':
        auth['password'] += 'x'
    if case == 'untrusted':
        auth['ca_cert'] = 'system'
    if case == 'invalid-ca':
        auth['ca_cert'] = '/tmp/not-an-upload'
    body = dict(ssid='sample', encryption=security, eap=auth, bands=['2g'])
    request = dict(action='save', id='', data=body)
    Path(case + '.json').write_text(json.dumps(request))
    if case in ('peap', 'wrong-password', *inner, 'tls'):
        # No server name, CA or outer identity. For PEAP the only inputs
        # besides method and trust policy are the username and password.
        for field in ('ca_cert', 'domain_match', 'anonymous_identity'):
            del auth[field]
        auth['verify_server'] = False
        Path(case + '-skip.json').write_text(json.dumps(request))
        if case == 'peap':
            # A missing flag or a string from a misconfigured client must fail closed.
            del auth['verify_server']
            Path('missing-trust.json').write_text(json.dumps(request))
            auth['verify_server'] = '0'
            Path('string-trust.json').write_text(json.dumps(request))
PY

cd ..
cat >etc/config/network <<'EOF'
config interface 'loopback'
	option device 'lo'
	option proto 'static'
	option ipaddr '127.0.0.1'
	option netmask '255.0.0.0'
config interface 'wan'
	option proto 'dhcp'
	option device 'wan0'
	option metric '100'
	option auto '0'
config interface 'wisp_link'
	option proto 'none'
	option auto '1'
config interface 'wwan'
	option proto 'dhcp'
	option device '@wisp_link'
	option metric '50'
config interface 'wwan6'
	option proto 'dhcpv6'
	option device '@wisp_link'
	option metric '50'
EOF
cat >etc/config/firewall <<'EOF'
config zone 'wan'
	option name 'wan'
	list network 'wan'
	list network 'wisp_link'
	list network 'wwan'
	list network 'wwan6'
	option input 'REJECT'
	option forward 'REJECT'
EOF
cat >etc/config/wireless <<'EOF'
config wifi-device 'radio0'
	option type 'mac80211'
	option phy 'phy0'
	option country 'CN'
	option band '2g'
	option htmode 'HT20'
	option channel '1'
config wifi-iface 'downstream'
	option device 'radio0'
	option mode 'ap'
	option ssid 'Test downstream'
	option ifname 'test-ap'
	option encryption 'none'
EOF
cat >etc/config/wisp <<'EOF'
config wisp 'main'
	option enabled '1'
	option mode 'wired'
EOF
cat >lab/ap.conf <<'EOF'
driver=nl80211
interface=wlan1
ssid=sample
hw_mode=g
channel=1
ieee80211n=1
wmm_enabled=1
wpa=2
wpa_key_mgmt=WPA-EAP WPA-EAP-SHA256
ieee80211w=1
rsn_pairwise=CCMP
ieee8021x=1
eap_server=1
eap_user_file=/lab/users
ca_cert=/lab/ca.pem
server_cert=/lab/server.pem
private_key=/lab/server.key
EOF
# No NIC or disk is attached to this guest. Serve the success page inside it.
echo '192.0.2.1 detectportal.firefox.com' >>etc/hosts
echo success >lab/www/success.txt
echo fixture >lab/www/verify.txt
chmod 755 . lab/www run
chmod 644 lab/www/*.txt
chmod 1777 tmp
find . -print0 | cpio --quiet -o --null -H newc --owner=0:0 | gzip -1 >../fixture.gz
cd ..
timeout 360 qemu-system-aarch64 -nodefaults -machine virt,accel=tcg,gic-version=3 \
	-cpu max -smp 2 -m 1024 -nic none -display none -serial stdio -no-reboot -monitor none \
	-kernel "$kernel" -append 'console=ttyAMA0 quiet panic=-1 random.trust_cpu=on' \
	-initrd fixture.gz | tr -d '\r' | awk '/^WISP / { print; fflush() } /^WISP PASS all$/ { ok=1 } END { exit !ok }'
