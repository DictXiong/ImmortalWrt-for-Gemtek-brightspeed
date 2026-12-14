#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# PID 1 inside the disposable guest created by enterprise-hwsim.sh only.
[ "$$" = 1 ] && [ -f /lab/modules ] && [ -f /lab/ap.conf ] || exit 2
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
exec </dev/console >/dev/console 2>&1
stage=init
finish() {
	[ "$stage" = "done" ] || echo "WISP FAIL $stage"
	poweroff -f
}
trap finish EXIT
set -eu
umask 022
mkdir -p /lib/modules/"$(uname -r)" /var/run/ubus /run/netns /tmp/state /tmp/.uci /tmp/sysinfo \
	/var/run/uci /var/lock /tmp/resolv.conf.d /tmp/log /tmp/etc /tmp/hosts
echo '{}' >/tmp/sysinfo/board.json
while read -r mod; do insmod "$mod"; done </lab/modules

stage=upstream
ip link set lo up
ip netns add ap
iw phy phy1 set netns name ap
iw wlan0 del
ip netns exec ap ip link set lo up
ip netns exec ap hostapd /lab/ap.conf >/tmp/ap.log 2>&1 &
sleep 1
ip netns exec ap ip addr add 192.0.2.1/24 dev wlan1
ip netns exec ap dnsmasq -k -C /dev/null -u root --pid-file=/tmp/labdns.pid \
	--no-resolv --no-hosts --bind-interfaces --interface=wlan1 --dhcp-leasefile=/tmp/leases \
	--dhcp-range=192.0.2.20,192.0.2.30,255.255.255.0,1h >/tmp/dns.log 2>&1 &
ip netns exec ap uhttpd -f -h /lab/www -p 192.0.2.1:80 >/tmp/web.log 2>&1 &

stage=services
ubusd >/tmp/bus 2>&1 &
sleep 1
procd -S >/tmp/procd 2>&1 &
logd -S 128 >/tmp/logd 2>&1 &
ubus -t 10 wait_for service
/etc/init.d/wpad start
ubus -t 10 wait_for wpa_supplicant
netifd -S >/tmp/net 2>&1 &
ubus -t 10 wait_for network
/etc/init.d/wisp start
/etc/init.d/rpcd start
ubus -t 10 wait_for wisp session
uhttpd -f -h /www -p 127.0.0.1:8090 -u /ubus >/tmp/luci.log 2>&1 &
sleep 3
umask 077
stage=rpc
login() {
	ubus call session login "$(jq -c --arg name "$1" '.username=$name' /lab/session.json)" |
		jq -re .ubus_rpc_session
}
session=$(login fixture)
admin=$(login root)
operator=$(login operator)
rpc() {
	printf '{"jsonrpc":"2.0","id":1,"method":"call","params":["%s","wisp","%s",%s]}' \
		"${3:-$session}" "$1" "$2" >/tmp/request
	curl -fsS -m 25 -H 'Content-Type: application/json' --data-binary @/tmp/request \
		http://127.0.0.1:8090/ubus >/tmp/response
	jq -ce 'select(.result[0]==0)|.result[1]' /tmp/response
}
stage=password-permissions
ubus call wisp status | jq -e '.ok and .can_reveal == false' >/dev/null
rpc status '{}' | jq -e '.ok and .can_reveal == false' >/dev/null
rpc status '{}' "$operator" | jq -e '.can_reveal == false' >/dev/null
rpc status '{}' "$admin" | jq -e '.can_reveal == true' >/dev/null
stage=password-save
personal=$(jq -cn --rawfile key /lab/wifi \
	'{action:"save", id:"", data:{ssid:"Personal", encryption:"sae", key:($key | rtrimstr("\n"))}}')
saved=$(rpc change "$personal" | jq -re 'select(.ok)|.id')
query=$(jq -cn --arg id "$saved" '{id:$id,ssid:"Personal",encryption:"sae",bssid:""}')
stage=password-acl
if rpc reveal "$query" >/dev/null; then exit 1; fi
jq -e '.error.code == -32002 or .result[0] == 6' /tmp/response >/dev/null
stage=password-session
rpc reveal "$query" "$operator" | jq -e '.ok == false and (has("key") | not)' >/dev/null
ubus call wisp reveal "$query" | jq -e '.ok == false and (has("key") | not)' >/dev/null
stage=password-reveal
rpc reveal "$query" "$admin" | jq -e --rawfile key /lab/wifi \
	'. == {ok:true,key:($key | rtrimstr("\n"))}' >/dev/null
rpc status '{}' "$admin" | jq -e '.networks[0].has_key and (.networks[0] | has("key") | not)' >/dev/null
ubus call session destroy "{\"ubus_rpc_session\":\"$admin\"}"
stale=$(printf '%s' "$query" | jq -c --arg sid "$admin" '.ubus_rpc_session=$sid')
ubus call wisp reveal "$stale" | jq -e '. == {ok:false,error:"key_unavailable"}' >/dev/null
admin=$(login root)
rpc change "{\"action\":\"remove\",\"id\":\"$saved\",\"data\":{}}" | jq -e '.ok' >/dev/null
rpc reveal "$query" "$admin" | jq -e '.ok == false and (has("key") | not)' >/dev/null
echo 'WISP PASS personal password ACL and session checks'
stage=scan
rpc scan '{"band":"2g"}' | jq -e '.ok and (.results|any(.ssid=="sample" and .encryption=="wpa3-mixed"))' >/dev/null
echo 'WISP PASS scan'

verify_link() {
	ubus call service list '{"name":"wisp","verbose":true}' >/tmp/service
	ubus call network.wireless status >/tmp/wireless
	if grep -Eq '"(identity|anonymous_identity|password|private_key|private_key_passwd|client_cert|ca_cert)"' \
		/tmp/status /tmp/service /tmp/wireless; then return 1; fi
	ucode -e 'let fs = require("fs");
		if (fs.stat("/etc/config/wisp_local").mode != 0600 ||
		    fs.stat("/var/run/wisp/credential").mode != 0600 ||
		    fs.stat("/var/run/wpa-supplicant-wisp0.conf").mode != 0640)
			die("credential permissions");'
	jq -e '.ipv4 != "" and .uplink == "wireless"' /tmp/status >/dev/null
	ping -I wisp0 -c 2 -W 2 192.0.2.1 >/tmp/ping
	grep -q ' 0% packet loss' /tmp/ping
	test "$(curl -fsS --interface wisp0 -m 4 http://192.0.2.1/verify.txt)" = fixture
}

reject() {
	stage="$1/reject"
	rpc change "$(cat /lab/"$1".json)" | jq -e --arg expected "$2" '.ok == false and .error == $expected' >/dev/null
	rpc status '{}' | jq -e '.ok and .networks == []' >/dev/null
	echo "WISP PASS $1 $2"
}

check() {
	stage="$1/save"
	reply=$(rpc change "$(cat /lab/"$1".json)")
	id=$(echo "$reply" | jq -re 'select(.ok)|.id')
	stage="$1/credential-boundary"
	query=$(jq -c --arg id "$id" '{id:$id,ssid:.data.ssid,encryption:.data.encryption,bssid:""}' /lab/"$1".json)
	rpc reveal "$query" "$admin" | jq -e '. == {ok:false,error:"key_unavailable"}' >/dev/null
	stage="$1/connect"
	rpc change "{\"action\":\"connect\",\"id\":\"$id\",\"data\":{}}" | jq -e '.ok' >/dev/null
	for _ in $(seq 1 50); do
		sleep 1
		rpc status '{}' >/tmp/status
		result=$(jq -r 'if .state=="error" then .message else .state end' /tmp/status)
		case "$result" in online|*_failed|timeout) break ;; esac
	done
	stage="$1/$result"
	test "$result" = "$2"
	case "$1" in
		*-skip)
			jq -e --arg id "$id" '.networks[] | select(.id == $id) | .eap |
				.verify_server == false and (has("domain_match") or has("custom_ca") | not)' /tmp/status >/dev/null
			if [ "$result" = online ]; then
				conf=/var/run/wpa-supplicant-wisp0.conf
				if grep -Eq '^[[:space:]]*(ca_cert|domain_match|anonymous_identity)=' "$conf"; then return 1; fi
			fi ;;
		*) jq -e --arg id "$id" '.networks[] | select(.id == $id) | .eap.verify_server == true' /tmp/status >/dev/null ;;
	esac
	if [ "$result" = online ]; then verify_link; fi
	stage="$1/cleanup"
	rpc change '{"action":"disconnect","id":"","data":{}}' | jq -e '.ok' >/dev/null
	sleep 3
	test ! -e /var/run/wisp/credential
	test ! -e /var/run/wpa-supplicant-wisp0.conf
	test ! -e /var/run/wpa-supplicant-wisp0.conf.prev
	test ! -e /sys/class/net/wisp0
	rpc change "{\"action\":\"remove\",\"id\":\"$id\",\"data\":{}}" | jq -e '.ok' >/dev/null
	if grep -Eq '(private_key|identity|password|client_cert|ca_cert)' /etc/config/wisp_local; then return 1; fi
	echo "WISP PASS $1 $result"
}

reject invalid-ca invalid_ca
reject missing-trust invalid_domain
reject string-trust invalid_trust
check peap online
check wrong-name certificate_failed
check tls online
check untrusted certificate_failed
check peap-skip online
check wrong-password-skip auth_failed
check wrong-password auth_failed
check ttls online
check ttls-pap online
check ttls-eap online
check tls-der online
check ttls-skip online
check ttls-pap-skip online
check ttls-eap-skip online
check tls-skip online
check untrusted certificate_failed
stage="done"
echo 'WISP PASS all'
