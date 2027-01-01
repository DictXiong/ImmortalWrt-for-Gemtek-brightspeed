# XR1710G, W1700K and W1701K full edition

For AP installation, upgrades and recovery, see the [Full AP operation guide](xr1710g-ap-operations.en.md) or its [Chinese version](xr1710g-ap-operations.md).

The `full` edition combines hardware/driver fixes, LuCI improvements, commonly
useful command-line tools, `wrtix-agent` and `wrtmesh`. Its `gateway` and `ap`
build roles share source, drivers, pinned feeds and the wrtix version. The role
sets the initial network configuration. Both roles include boot recovery on
XR1710G Legacy, W1700K UBI 2.0 and W1701K UBI 2.0. No owner public keys, shared password,
custom maintenance subnet, personal AP policy or MAC allocator is included. The Full-only `xr1710g-cli` package provides
an offline ys zsh prompt, One Dark Vim theme and tmux defaults. Interactive root
terminals enter zsh; the account shell remains `/bin/ash`, so remote commands,
failsafe and package removal retain the normal shell. These defaults work before
wrtix enrollment and carry no authentication material.

The fwtool metadata field `firmware_variant` records the factory default role.
AP images use `ap` and gateway images use `router`. This marker describes the
image even when an upgrade keeps a different running network configuration.

Both roles include `umdns` for mDNS discovery, with logical-network IPv4 source
selection, and `arp-scan` with its MAC vendor database for on-demand LAN
diagnostics. `arp-scan` does not run a background service. These packages are
required by both build-configuration and installed-package manifest checks.

For MLO stations, cfg80211 selects the current and average signal independently
from the most recently active link reporting each value. A zero dBm reading
on an unused link no longer hides a valid sample. Per-link data stays intact.

When DHCP is enabled, dnsmasq can issue leases before the first time sync.
A wall clock step preserves the remaining lease time and updates DHCP host
records. LuCI still reads Unix expiry times from the standard lease files.
Each instance keeps its clock offset in RAM under `/var/run/dnsmasq/` for
service restarts during the same boot. Replacing or editing the lease file
invalidates that offset. A power cycle clears this state.

Both roles use BBR by default for new TCP connections on the router.
The `kmod-tcp-bbr` package loads `tcp_bbr` and sets
`net.ipv4.tcp_congestion_control=bbr` in `/etc/sysctl.d/12-tcp-bbr.conf`.
Settings in `/etc/sysctl.conf` take precedence. Check the active default with
`sysctl -n net.ipv4.tcp_congestion_control`. For bridged and routed traffic,
each endpoint selects its own congestion control algorithm.

The AN7581 development baseline keeps the CPU clock supplied by boot firmware.
Linux CPU DVFS, governor/maximum-frequency controls and the `cpufreq` package
are disabled following naoki's
`16aa9e1c9ba1` fault mitigation. Full configuration and package checks forbid
`cpufreq`; image/rootfs audits reject the retired CPU DVFS bindings and boot
inputs. Four-core PSCI startup, thermal shutdown, fan control and NPU/PPE
features remain in the source. This does not establish hardware stability for
the new integration build.

CLI assets live in `/usr/share/xr1710g-cli`, with the login hook at
`/etc/profile.d/80-xr1710g-cli.sh`. Create the adjacent
`80-xr1710g-cli.hush` file to disable automatic zsh entry. Optional user overrides
are `/root/.zshrc.local`, `/root/.vimrc.local` and `/root/.tmux.conf.local`.
History and editor caches use a private RAM directory rather than flash.

Choose the default network role when building or downloading:

| Role | Initial network and management |
| --- | --- |
| `gateway` | WAN uses DHCP and NAT. On the W1701K, the left port is WAN. The LAN provides DHCP at `192.168.1.1`, and administration is blocked on WAN. |
| `ap` | All Ethernet ports form one LAN bridge. The AP obtains DHCP/DHCPv6 addresses from its upstream and does not serve DHCP or IPv6 RA. Find its address in the upstream lease table. |

AP mode has no preset maintenance IPv4 address or local DHCP server. An offline
direct connection therefore needs a separately prepared management path. The
physical WAN port is a LAN bridge member in AP mode, including for management.
Use an unconfigured image on a trusted network: the initial root password is
empty and SSH uses LAN port 22 in both roles. Set authentication before exposing
management elsewhere. Role defaults apply only to a fresh/reset configuration;
upgrading while retaining configuration does not convert its network role.
Wireless interfaces are disabled initially. wrtmesh ships no predefined peers
or ESS profiles. Choose the actual regulatory country and Wi-Fi security
before enabling radios. The full-edition marker suppresses upstream preset
wireless credentials and country overrides; it does not rewrite retained settings.

LuCI/UCI provides normal router configuration without installing Nix or using
wrtix. Optional declarative management uses the separately pinned wrtix tools. User profiles
supply topology, SSIDs, VLANs, addresses, secrets and roaming policy. The agent
itself has no such defaults. See [configuration ownership](dicttech-config-format.md),
[access and maintenance](dicttech-maintenance.md), and [acceptance](dicttech-acceptance.md).

## W1700K GPS and BLE

Both W1700K roles include the [OpenWrt GPS page](https://github.com/openwrt/luci/commit/936c3f4bc8a246a94365e81903759698274987fc)
under **Status → GPS**. The local package adds Simplified Chinese. The page
shows the fix, satellites, sky plot, receiver and recent NMEA sentences.
A receiver reporting NMEA with no fix may need a clearer view of the sky.
Coordinates and raw NMEA are private. Only open the OpenStreetMap link if
you want to share the position with that site.

The [Airoha UART fix](https://github.com/h0m3us3r/w1700k-sdr/pull/35)
corrects the common driver and the AN7581 high-speed clock. The console
stays on the separate ns16550 port. Remove any previous baud rate workarounds
from local clients when moving to this driver.

| W1700K port | Module | Settings | Default owner |
| --- | --- | --- | --- |
| `/dev/ttyS1` | EFR32MG21 BLE network coprocessor | 115200, 8N1, no flow control | Free for one BGAPI client |
| `/dev/ttyS2` | AG3352 GNSS | 921600, 8N1, no flow control | `gpsd` |

The W1700K default in `/etc/config/gpsd` selects the onboard receiver in
read-only mode and listens on loopback port 2947. Retained settings take
precedence. Set `gpsd.core.enabled` to `0`, commit the configuration and
restart the service to release the port. Use `ubus call gpsdui status`
locally to check reception while the service owns it. No clock source is
configured by this integration. XR1710G and W1701K Full images omit the
GPS service and page.

### BLE sensors

W1700K Full AP and Gateway include `ble-gateway` and `luci-app-ble-gateway`.
Collection and MQTT publishing are off by default. The onboard MG21 keeps
its stock BGAPI firmware (HW 1.0, stack 4.2.1 build 342). Stop other
clients of `/dev/ttyS1` before using the gateway.

1. In **Services → BLE Gateway**, scan for sensors. A manual scan listens
   for about 13 seconds or shares the current listening window. This works
   with collection disabled. Results are visible for two minutes. The
   encrypted marker means at least one frame in this scan was encrypted.
2. Check the address and type against your device before adding it. Use
   a stable public or random address. Configure up to 32 sensors.
3. Choose a driver from the table below. For an encrypted device, provision
   its key file separately. Leave the broker empty to keep readings local.
4. Enable collection, save and apply. Check `ubus call ble-gateway status`.
   The asynchronous method `ubus call ble-gateway scan` requests discovery
   only. Check `status` for its result. Retry later if the radio is busy.

| Driver | Method | Key policy |
| --- | --- | --- |
| `mibeacon` | Stock Xiaomi LYWSD03MMC, LYWSD02MMC and MJWSD06MMC, MiBeacon v4/v5 broadcasts | Requires the device BindKey. Accepts only authenticated measurements. |
| `bthome` | BTHome v2 broadcasts, including compatible custom firmware configured for BTHome | Plaintext only by default. Set `bindkey_file '1'` for encrypted data only. |
| `qingping` | Qingping format (0xFDCD) on CGG1, CGG3, CGD1, CGDK2, CGP1W, CGP23W, CGP22C and CGDN1 | Unencrypted. Omit the key. |
| `govee` | Govee H5102, H5100 and H5075 complete reports with service UUID 0xEC88 | Unencrypted. Omit the key. |
| `thermopro` | ThermoPro TP357 and TP359 complete reports | Unencrypted. Omit the key. |
| `lywsd03mmc` | Explicit active GATT polling of the stock Xiaomi LYWSD03MMC | No key file. Each poll opens a connection, subscribes to notifications and disconnects. |

All five passive drivers listen without connecting, even on key errors.
Govee and ThermoPro need the complete local name and manufacturer data in
one report. Some devices, including versions of H5075, require an active
scan to obtain these fields and may remain invisible. Scan results identify
candidate models. Check for an accepted sample before relying on the sensor.
An address match alone cannot authenticate an unencrypted broadcast.

Passive drivers report temperature, relative humidity and battery level
when present. ThermoPro battery levels are coarse estimates (1, 50 or 100%).
Qingping may also report pressure (hPa), illuminance (lx), `co2` (ppm),
`pm25` and `pm10` (µg/m³). Only CO₂ measurement tag 0x13 updates `co2`.
The capability bitmap in tag 0x18 has no measurement value. BTHome
supports voltage, low battery, pressure, illuminance and a second temperature.
Unsupported BTHome object types cause the entire frame to be discarded.
An unencrypted Xiaomi identification frame can identify the model without
carrying any measurements. The gateway does not bind or update sensors.

Here is a local-only `/etc/config/ble_gateway` example. Replace the
synthetic address, then install the key for this sensor.

```uci
config gateway 'main'
    option enabled '1'

config device 'desk'
    option driver 'mibeacon'
    option name 'Desk'
    option address '02:00:00:00:00:AB'
    option address_type 'public'
    option interval '300'
```

For encrypted sensors use `/etc/ble-gateway.<id>.key`. The ID is the lower-case
address without separators, followed by `_p` for public or `_r` for random.
The example needs `/etc/ble-gateway.0200000000ab_p.key`. Install a regular
root-owned file with mode `0600` containing 32 hexadecimal digits with an
optional final LF. Keep the key out of UCI, logs and firmware. Run
`/etc/init.d/ble-gateway restart` after changing credentials or editing UCI manually.
With wrtix, manage the UCI package, packages, service and individual secret
files together. Restart on UCI or secret changes. Local edits may be
overwritten at deployment.

Set `interval` to 60–86400 seconds (default 300). For broadcasts it is the
expected reporting interval. The gateway listens in shared 12.5-second
windows and combines fresh fields within each window. It pauses scanning
during MQTT delivery and for up to one due GATT transaction between windows.
For GATT, the interval starts when the previous attempt finishes.

- `reports` counts matching broadcasts. `encrypted` counts those with the
  encryption flag. `accepted` counts valid new frames. `duplicates` tracks
  suppressed repeated packet IDs or old encrypted counters. This state
  lives in RAM and resets with the service.
- `no_objects` indicates a frame without measurements. `key_file` indicates
  an absent or invalid key file. `authentication` means validation failed.
  Check the device, key and file permissions. Rejected frames never refresh
  a reading. `seen_age` alone only indicates radio reception.
- `last_sample` contains only the latest successful sample. For broadcasts,
  `readings` also holds the latest value and age of each field. Fields expire
  independently after three intervals. A device with no fresh sample goes
  offline. A new temperature reading cannot refresh an old battery reading.

### MQTT consumers

Under `main`, set `host` to the broker hostname or IP address covered by its certificate.
TLS uses the system CA bundle and defaults to port 8883. Set `port` to override it.
For a private broker, install the PEM CA certificate in `/etc/ble-gateway.ca.crt`
and set `ca_file '1'`. This selects only that file for the MQTT connection.
A missing or invalid file blocks publishing. Keep TLS enabled and restart
the service after changing the certificate. Setting `tls` to `0`
uses cleartext and defaults to 1883. Use a dedicated account with publish
access only to the required topics. Set `username` and `password_file '1'`
to read a single line from `/etc/ble-gateway.password` (root, mode 0600).
Provision this file through a secret manager and check it after upgrades.
The file is outside UCI. Access to change the broker must be trusted.

Each sensor with fresh fields publishes one JSON object per scan window
or successful GATT poll at QoS 1 without retention.
For the example above the default `topic` prefix gives `ble/0200000000ab_p/state`.
Treat device IDs as private. Temperature is in °C, relative
humidity in percent, battery voltage in mV and the timestamp in Unix seconds.

```json
{"id":"0200000000ab_p","driver":"mibeacon","timestamp":1780000000,"temperature":21.3,"humidity":47.5}
```

- Telegraf can subscribe to `ble/+/state` with `inputs.mqtt_consumer`. Use
  `id` and `driver` as tags, `timestamp` as the Unix time key and measurements as
  numeric fields. Skip absent fields when reports arrive separately. Match
  the existing InfluxDB measurement and field names before switching a
  Grafana dashboard to this source.
- For Home Assistant enable the MQTT integration and set `discovery '1'`.
  Each observed field has a retained config at
  `<discovery_prefix>/sensor/ble_<id>_<field>/config` (default prefix
  `homeassistant`). Low battery uses `binary_sensor`. Passive entities
  subscribe to individual `ble/<id>/state/<field>` values so missing
  fields can expire independently. GATT entities share the JSON topic.
  After changing driver or prefix or removing a device, clear obsolete
  configs with empty retained publications.
- `mqtt` reports the last publish outcome independently of BLE connectivity.
  A broker outage drops the sample from MQTT. The next sample triggers another
  attempt. QoS 1 can deliver duplicates, so consumers should keep the device
  ID and sample timestamp.

See the [driver contract and tests](../package/dicttech/ble-gateway/README.md)
for adding another device.

## LuCI themes

Full installs the [MaoFan fork](https://github.com/DictXiong/luci-theme-maofan)
and Glass in both roles on all three boards. On first boot, the theme packages
register their entries. Full selects MaoFan if no installed theme is selected.
A configuration-preserving upgrade keeps Glass or another installed theme
and the existing LuCI language. Change either under **System → System →
Language and Style**. The original **Status → Overview** remains available.

MaoFan uses the installed wrtmesh overview and links to Wireless WAN when
LuCI exposes that menu. Switching to Glass removes the dashboard from the
menu and stops its collector. The dashboard keeps history in RAM, so a reboot
clears it. Offload settings and hardware-offloaded connections observed in
conntrack are displayed separately. Per-client counters can be incomplete
when traffic bypasses the kernel.

The login page uses a built-in gradient or local images. NAT testing sends a
STUN request only after confirmation. The theme leaves accounting settings
and DHCP leases to the system. Theme updates follow the signed firmware and
package workflow.

## LED control

On XR1710G, W1700K and W1701K, green stays on while the port has
link. Amber flashes on transmit or receive and stays off at idle.
Both LEDs are dark without link. Color is independent of link speed.
On ports exposed through the Linux LED class, an existing UCI rule
for a particular LED takes precedence, including after an upgrade.
If the system configuration omits a port LED, the service reapplies
its board rule on startup and restore without writing to UCI.

Open **System → LED Configuration**. Select **Status and Wi-Fi LEDs**,
**Ethernet port LEDs**, or both. Choose a mode and click **Save & Apply**.

| Mode | Behaviour |
| --- | --- |
| Normal operation | Use the existing LED rules. This is the default. |
| Keep selected LEDs off | Mute the selected groups after normal startup, including after a reboot. |
| Turn off on a schedule | Mute the selected groups from the first time up to, but excluding, the second time. |

For example, 22:00 to 08:00 crosses midnight. At 08:00 the original rules
resume. Daytime intervals work too. Use two distinct 24-hour times in the
router's local timezone. Check **System → System** when travelling. The
router uses its current clock at boot, checks each minute in scheduled
mode and reevaluates on NTP steps and stratum changes. Until the clock is
correct the lights may switch at the wrong time.

**Turn off now** immediately mutes just the checked groups. **Restore now**
returns both groups to their normal rules. Neither button saves the form or
needs Internet access. The temporary choice lasts until the next scheduled
change, a reload of system settings or a reboot. Boot, recovery and upgrade
indicators remain available. Individual LED rules can be edited while muted.

The last UCI `system` section holds each device's policy. The existing
`leds_off=1` setting continues to work. A missing option or `0` selects
normal operation. The value `schedule` uses `leds_start` and `leds_end`
(defaults 22:00 and 08:00). Both `leds_status` and `leds_ports` default to
`1`. Set one to `0` to exclude that group. If editing UCI manually, commit
the system configuration and run `reload_config` to update the LED service
and scheduler. No crontab changes are needed.

XR1710G with RTL8261BE and W1700K with RTL8261N use a PHY output mask for the two
high-speed ports. W1701K masks the EN8811H outputs while retaining
hardware triggers. The remaining LEDs, including the W1700K RTL8261CE
variant, use Linux LED class devices and the configured LED rules.
The override does not change link negotiation or require a reboot.

To check a board, observe both port colors with a cable connected and
traffic flowing. Check each group separately, then both. Reboot during
the muted period and check again after clock synchronization. Confirm
that the original link and activity patterns return at the end time and
that switching the lights leaves link counters unchanged. A PHY can blink
with reported brightness zero, so sysfs alone cannot verify darkness.

## Client names on an AP or gateway

LuCI reads static DHCP bindings and active local leases on each request.
For an unnamed multi-link device (MLD), it also checks the MACs of its
active links. Both roles include `client-hints`, which refreshes link
associations, DNS PTR, mDNS and vendor hints in RAM every 30 seconds.
Opening a status page triggers no network queries. DNS takes precedence
over mDNS. Wi-Fi history keeps the last known hostname and shows a vendor
only when no hostname is available.

To name an unidentified client, edit its name in MaoFan's device details
and save. This name is local to MaoFan on that device. The details show the
original hostname and its source when available. Clear the field and save to
restore the automatic name. The edit leaves DHCP, DNS and Mesh reports
unchanged. A rotating private MAC may appear as a new client.

The default network is `lan`. Its ARP and IPv6 neighbor entries associate
addresses with MACs. The sampler reads the local `umdns hosts` cache for
matching `.local` names. It does not scan the subnet.
Make sure [umdns listens on the intended logical network](umdns-netifd-addresses.md).
For ordinary PTR queries it uses an on-link DNS server advertised on that
network, or the explicitly configured server.

A bridge may know the wireless station but have no neighbor entry for it.
If the gateway already maintains a private DNS zone with MAC aliases, add
both options below to the existing `config settings 'main'` section. Do not
enable them until the gateway answers locally and the guest resolver is
isolated. There is no default zone or server.

```uci
        option server '192.0.2.1'
        option mac_dns_domain 'clients.home.arpa'
```

Run `/etc/init.d/client-hints reload` after editing the settings.
For station `02:00:00:00:00:41`, the AP asks that resolver for A and AAAA
records of `m-020000000041.clients.home.arpa` and looks up each address
by PTR. For example, a Kea gateway with `leaseDNS` can publish
`reserved-pc.clients.home.arpa` for a matching active reservation even
when the client sends no hostname. The AP displays `reserved-pc` with
source `dns`. Ordinary OpenWrt DHCP does not create MAC aliases automatically.
For the main network the AP accepts only on-link addresses. It tries
active MLD links, skips ambiguous results and ignores synthetic PTR names.
Enabling aliases exposes MAC addresses to the specified resolver and its logs.
To stop, remove both options and reload the service before removing the zone
on the gateway.

For a bridged guest SSID, the same LAN resolver can publish guest leases
under `guest.clients.home.arpa`. Add a section named after the logical
network in `/etc/config/client_hints` and replace the example prefixes
with its actual DHCP subnets.

```uci
config network 'guest'
        list subnet '198.51.100.0/24'
        list subnet '2001:db8:2::/64'
```

Reload `client-hints` to apply the prefixes. Each sample checks the current
wireless bindings, including all links of a multi-link device. On an AP
interface bound exclusively to `guest`, the station above uses
`m-020000000041.guest.clients.home.arpa`.
The sampler accepts only addresses in the configured guest prefixes and
PTR names in the guest subdomain. It ignores stale LAN neighbors and LAN
mDNS names for these stations. The AP needs no guest IP or guest DNS listener.
Keep the LAN resolver inaccessible to guests. Anyone with access to that
resolver can look up guest records. Treat client-supplied names as untrusted.

On the device, check `ubus call luci-rpc getHostHints` for `name`,
`name_source`, `vendor`, `ipaddrs` and `ip6addrs`.
Unknown metadata is omitted. Check `ubus call umdns hosts '{"array":true}'`
for addresses that can be matched. Both commands can expose personal data.
The bounded cache is `/var/run/client-hints/hosts.json`. After three
missed refresh intervals LuCI ignores it and keeps native static and DHCP
hints. In `/etc/config/client_hints`, set `option dns '0'` or `option mdns '0'`
to disable individual resolvers, or `option enabled '0'` to stop sampling.
Reload the service after changes.

## Wireless WAN (WISP)

See the [travel guide](wisp.en.md) or [中文说明](wisp.md). Both images contain
the same packages. The `wisp` service starts a local ubus API only when a
logical WAN exists. In an unconfigured gateway, automatic wireless association
is off. A controller can pre-provision the following resources before enabling
the service.

- `wisp_link` is a protocol-free, autostart interface. `wwan` (DHCP) and
  `wwan6` (DHCPv6) bind to `@wisp_link`. All three belong to the WAN firewall
  zone. Use a lower IPv4 metric on wireless than on Ethernet, such as 50 and
  100 respectively. Firmware-managed standalone setup provides these defaults.
- The optional private UCI package `wisp` has a named `wisp` section `main`
  with `enabled` and `mode` (`auto`, `wired` or `wireless`), plus named
  `uplink` sections. Each supplies `ssid`, `encryption`, a private `key` for
  personal networks or an EAP profile for enterprise networks, and optionally
  `priority`, `auto_connect`, `bssid`, `hidden`, a list of `bands` and `mlo`.
  A declared `vpn_interface` can
  rebind a netifd OpenVPN interface after the gateway changes. No personal
  network, peer or VPN name is built in.
- Use `wpa2`, `wpa3-mixed` or `wpa3` for enterprise uplinks. Set `eap_type`
  to `peap`, `ttls` or `tls`. Each profile requires `identity`. The outer
  `anonymous_identity` is optional. PEAP and TTLS require `password` and
  `auth` (`MSCHAPV2`, or for TTLS also `PAP` and `EAP-MSCHAPV2`). TLS
  requires `client_cert`, `private_key` and optionally `private_key_passwd`.
  Encode each entire PEM or DER file as a single base64 string. The file
  limit is 12 KiB before encoding. These are flat UCI options. The
  `wisp.change` RPC accepts them together in `data.eap` and never merges
  partial credentials. Use 1–253 bytes per identity or password, without
  ASCII control characters.
- Server authentication is on by default. Provide an exact DNS
  `domain_match` and `ca_cert` (`system` or a custom CA). To explicitly
  accept an unverified server for this one network, use UCI
  `option verify_server '0'` or JSON `"verify_server": false` in `data.eap`
  and omit both `domain_match` and `ca_cert`. This exposes the client to
  impersonation. Missing fields alone never opt out. The status API reports
  the effective boolean in `networks[].eap.verify_server`. Changing trust
  requires a complete new credential set.
- Reserve `wisp_local` for the device. Use mode 0600 for both UCI files.
  Keep local overrides out of controller snapshots. When migrating a managed
  fleet, include the network interfaces and firewall zone in its transaction.
  The runtime refuses to modify incomplete managed network definitions.
- procd supplies a temporary `wisp0` station to netifd. The supplicant writer
  resolves a per-association credential in private RAM. A token references that
  credential so service metadata and the status API omit identities, passwords,
  certificate data and keys. The gateway retains its existing AP definitions
  in `wireless`.
- The service binds HTTP checks to each output device. It expects Firefox's
  success text or a HiCloud 204 response. Redirects can indicate a portal.
  These probes provide a routing signal. They cannot prove public HTTPS,
  dual-stack forwarding or VPN reachability. Test those from a client.

### Testing enterprise uplinks without a physical AP

The rootfs regression suite checks EAP settings generated by the station
writer. For real handshakes, run the optional test from the source root
with a trusted, freshly extracted Gateway rootfs and an ARM64 `virt` kernel
that supports network namespaces, initramfs and `mac80211_hwsim`. Supply the
matching module directory including `modules.dep`, CCM and CMAC. The host
needs Bash, QEMU system emulation, kmod, OpenSSL, Python 3, cpio, gzip and
the decompressor for the modules (xz or zstd).

```sh
TMPDIR=/path/to/private/scratch bash package/dicttech/wisp/tests/enterprise-hwsim.sh \
  /path/to/rootfs /path/to/Image /path/to/lib/modules/KERNEL_RELEASE
```

The test runs the Gateway userspace in a disposable VM without external
network interfaces. It creates an ephemeral CA, test accounts and a second
virtual radio for the AP. It checks scanning, the LuCI HTTP RPC with the
WISP ACL, positive and negative EAP results, DHCPv4, local ICMP and HTTP,
permissions and cleanup. All five authentication variants run with and
without server verification. The test rejects incomplete or mistyped trust
settings, rejects a wrong password even with verification off and checks
that switching back rejects an untrusted CA. The final marker is
`WISP PASS all`. Physical radios, public Internet and external RADIUS
services need separate tests.

## Optional IRQ affinity

IRQ affinity tuning is off by default on both roles. On one XR1710G with a
QCN Wi-Fi client, ping during saturated downlink lost 9 of 55 probes in each
of two runs with tuning enabled. Runs with kernel defaults lost 0 of 55 and
10 of 55 probes. The variation prevented attributing the loss to IRQ tuning,
and the tests showed no consistent improvement.

To try the tuning on the next boot, run `uci set xr1710g_irq.settings.enabled=1`,
then `uci commit xr1710g_irq` and reboot. Set the option back to `0`, commit it,
and reboot to restore the kernel's IRQ placement. An upgrade that retains an
existing explicit setting keeps that setting.

CAKE and NFQUEUE are available for explicit configuration. Full ships without
a CAKE shaper or NFQUEUE rule enabled, and bridger remains off by default.

## Building

```sh
WRTIX_SOURCE=/absolute/path/to/clean/wrtix \
WRTMESH_SOURCE=/absolute/path/to/clean/wrtmesh \
  bash scripts/dicttech/build-full.sh --role gateway --layout legacy --jobs 4
```

Select `--role ap` for the bridged DHCP-client default. Role and partition layout
are independent choices. Use `ubi` only for hardware already using that
bootloader/partition layout.
For the W1700K, select `--device w1700k --layout ubi`. Gateway uses the
10 GbE WAN port as its uplink. LAN2 (10 GbE), LAN3 and LAN4 (1 GbE) form
the LAN. AP bridges all four ports. The vendor bootloader and separate
chainloader occupy the first 7 MiB. Use the W1700K image for this layout.
For the Gemtek W1701K with its vendor bootloader and separate chainloader
partition, select `--device w1701k --layout ubi` with either role. This selects
the board target and image layout while using the same locked feeds and LuCI
defaults. Gateway uses `lan1` as WAN and `lan2` as LAN. AP bridges both ports.
Full Gateway and AP images on XR1710G Legacy, W1700K UBI 2.0 and W1701K UBI 2.0 support boot
recovery through LuCI with the matching second-stage U-Boot and state volume.
The command leaves the partition layout and bootloader in place. The build pins
all feeds and rejects a root `files/` overlay. Commit the source before building
a release. Use `--allow-dirty` for explicitly uncommitted local trials.
`--prepare-only` prepares feed/config inputs without compiling the image.

`configs/wrtix-source.json` and `configs/wrtmesh-source.json` record each standalone feed’s Git commit and archive hash.
GitHub Actions fetches `DictXiong/wrtix` and `DictXiong/wrtmesh` by default. The `wrtix_repository`
workflow input takes precedence over the `WRTIX_REPOSITORY` repository variable;
either override still has to supply the pinned commit and matching archive.
The build verifies and materializes both checkouts and includes both source
archives in the release bundle. The wrtmesh APK manages `/etc/config/wrtmesh` and
`/etc/config/wrtmesh_peers`, preserved during firmware sysupgrade. Package
upgrades migrate the historical roaming configuration and peer overrides.
Migration preserves mode-0600 source backups at
`/etc/wrtmesh/migration/roaming.uci` and `/etc/wrtmesh/migration/peers.uci`.
The init service is `/etc/init.d/wrtmesh` and runtime tools are under
`/usr/lib/wrtmesh`. Configuration producers must use these names and the new
UCI package names when preparing a subsequent deployment.
The package also owns the historical `/xr-roaming/` metadata and
`/cgi-bin/xr-mesh` aliases for communication with older peers.
The Mesh peer dialog selects actual local SSIDs. The package prepares local
controllers and learns BSSIDs from fresh peer snapshots after validating the
LAN IP/MAC binding. “Roaming enabled” means current candidate reports were
applied to hostapd; it is derived from worker evidence. Internal controller
names are not user input and do not need to match between nodes.
Declarative automatic SSID peer policy requires wrtmesh 6.4.1 or later.
Provisioners own their policy in `/etc/config/wrtmesh`; LuCI owns the separate
peer override file, which takes precedence by bridge MAC. Learned BSSIDs remain
runtime state and must not be written back into static peer policy.
The APK also installs `view/status/include/65_wrtmesh.js`, which LuCI loads on
Overview to show Mesh topology and remote wireless clients. For builds that
reuse a LuCI feed previously modified by the old Mesh patch, start from the
clean pinned LuCI checkout so the standard Wi-Fi Overview module is restored.

The finished FIT, extracted rootfs, package signatures and exact kmod set are
checked before publishing. Private keys, personal authentication material and
preset deployment state are prohibited. See [image checks](dicttech-image-checks.md),
[package checks](dicttech-package-checks.md), and the [paired-role release workflow](xr1710g-releases.md).
Fixes builds are retired; historical release assets and tags remain available.

A firmware upgrade and a wrtix configuration transaction are different operations.
Complete pending transactions before upgrading. Include a compatible agent in a
new image when preserving managed configuration. Configuration rollback cannot
restore firmware or arbitrary package installations.
