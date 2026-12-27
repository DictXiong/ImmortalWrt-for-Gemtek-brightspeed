# ImmortalWrt for XR1710G, W1700K and W1701K

[![Build](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/actions/workflows/xr1710g-release.yml/badge.svg?branch=master)](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/actions/workflows/xr1710g-release.yml)
[![Latest release](https://img.shields.io/github/v/release/DictXiong/ImmortalWrt-for-Gemtek-brightspeed?sort=date)](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/releases/latest)
[![Upstream](https://img.shields.io/badge/upstream-naoki66%20%40%20995de509-blue)](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed/commit/995de509c3cfe00c4880a7761b88cb1d964c8dbd)
[![Kernel](https://img.shields.io/badge/kernel-Linux%206.18-red)](target/linux/generic/kernel-6.18)
[![SoC](https://img.shields.io/badge/SoC-Airoha%20AN7581GT-orange)](target/linux/airoha/dts/an7581-xr1710g.dts)
[![License](https://img.shields.io/badge/license-GPL--2.0--only-green)](COPYING)
[简体中文](README.md)

Tri-band Wi-Fi 7 firmware for the Gemtek XR1710G, W1700K and W1701K. For each model you can build [Full Gateway and Full AP](docs/xr1710g-full.md) editions with LuCI, Airoha management pages, zsh, Vim and tmux.

[**Download firmware**](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/releases/latest) · [First installation](docs/xr1710g-ap-operations.en.md#first-installation) · [Keep settings during an upgrade](docs/xr1710g-ap-operations.en.md#keep-settings-during-an-upgrade) · [Wireless uplink](docs/wisp.en.md)

## What this fork adds to [upstream](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed)

- **W1700K support** covers the UBI 2.0 layout, two 10 GbE ports and two 1 GbE ports. Both roles show the [onboard receiver](docs/xr1710g-full.md#w1700k-gps-and-ble) under **Status → GPS** in LuCI.
- **W1701K support** covers the UBI 2.0 layout, both EN8811H Ethernet ports and all three Wi-Fi bands.
- Fresh installs use the [**MaoFan**](https://github.com/DictXiong/luci-theme-maofan) theme by default. The dashboard shows each client's signal strength, negotiated link rates and live upload and download speeds side by side.
- [**wrtmesh**](https://github.com/DictXiong/wrtmesh) manages roaming across APs with wired backhaul. When enabled, the dashboard shows the Mesh topology and wireless clients on each node.
- **Full Gateway includes [wireless WAN (WISP)](docs/wisp.en.md) by default.** Find and save Wi-Fi networks under **Network → Wireless uplink** in LuCI. The gateway supports hotel sign-in pages and 802.1X authentication. Automatic mode prefers Ethernet and can switch to a saved Wi-Fi network if the wired link goes down.
- [**wrtix**](https://github.com/DictXiong/wrtix) provides declarative configuration for multiple devices. Gateways can use upstream Wi-Fi networks provisioned through wrtix alongside those saved locally in LuCI.
- [Client names](docs/xr1710g-full.md#client-names-on-an-ap-or-gateway) come from DHCP, DNS and mDNS. APs can also resolve gateway leases through MAC aliases. Clear a local MaoFan name to restore automatic naming.
- Full AP and Full Gateway include **uacme** and LuCI's **Services → ACME certificates** page with Simplified Chinese translations. Certificate requests are disabled by default. Choose a certificate authority (CA) and validation method before enabling them.
- [**Staged boot recovery**](docs/xr1710g-ap-operations.en.md#daily-operation-and-recovery) works with a compatible second-stage U-Boot. After repeated boot failures the router enters OpenWrt failsafe, then U-Boot web recovery if failsafe also fails.
- [**Airoha bridge offload fixes**](docs/airoha-bridge-fallback-lifecycle.md) keep bridge port states in sync and correct forwarding database (FDB) aging.

## MaoFan dashboard

**Full AP · Dark mode**

[![AP dashboard with traffic history, tri-band Wi-Fi, Mesh topology, and signal strength and link rates on other nodes](docs/images/maofan-dashboard-ap.png)](docs/images/maofan-dashboard-ap.png)

<details>
<summary>Full Gateway · Light mode</summary>

[![Gateway dashboard with the wireless uplink shortcut, WAN status, NAT type and hardware offload](docs/images/maofan-dashboard-gateway.png)](docs/images/maofan-dashboard-gateway.png)

</details>

## Choose an image

The default builds target XR1710G Legacy, W1700K UBI 2.0 and W1701K UBI 2.0. Check that your model is listed in the release assets. Each model needs its own image. **Do not flash a Legacy image on an XR1710G that uses a full-UBI layout.**

Find your model and role in the table below. In the [latest release](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/releases/latest), download the file that contains the matching identifier and ends in `-sysupgrade.itb`. Verify it against `sha256sums` and back up your settings before flashing.

| Model and role | Filename identifier |
| --- | --- |
| XR1710G Gateway | `xr1710g-gateway-legacy` |
| XR1710G AP | `xr1710g-ap-legacy` |
| W1700K Gateway | `w1700k-gateway-ubi` |
| W1700K AP | `w1700k-ap-ubi` |
| W1701K Gateway | `w1701k-gateway-ubi` |
| W1701K AP | `w1701k-ap-ubi` |

## First installation and login

If you are starting from stock firmware, back up the critical factory partitions. Follow the serial guide for the [XR1710G](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/flashing-xr1710g.md), [W1700K](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/flashing-xr1710g.md#w1700k) or [W1701K](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/flashing-xr1710g.md#w1701k) to install the second-stage U-Boot, then follow the [firmware installation guide](docs/xr1710g-ap-operations.en.md#first-installation).

Wi-Fi and roaming are off after a fresh install or factory reset. Connect over Ethernet on a trusted network.

| Role | Ports and management address |
| --- | --- |
| **Gateway** | WAN obtains an address via DHCP. The gateway serves DHCP on the LAN and provides IPv4 NAT. Open `192.168.1.1` to manage the router. On the W1700K, WAN and LAN2 support 10 GbE. LAN3 and LAN4 support 1 GbE. On the W1701K, the left port is WAN and the yellow port on the right is LAN. |
| **Access point (AP)** | All Ethernet ports share one bridge. Connect any port to the upstream router and look up the AP in its DHCP lease table. The AP does not serve DHCP or send IPv6 router advertisements. |

Both roles start with an empty `root` password and SSH on LAN port `22`. Set a password immediately, then select your country and configure encryption before enabling Wi-Fi.

## Upgrades and recovery

- [**Keep your settings**](docs/xr1710g-ap-operations.en.md#keep-settings-during-an-upgrade) by upgrading through LuCI or `sysupgrade` on the running system. This leaves the partition layout, second-stage U-Boot and existing network settings in place. To change roles, you also need to change the network configuration.
- **LuCI** keeps the current theme if it is still installed. Switch between MaoFan and Glass under **System → System → Language and Style**.
- **Manually installed APKs**, especially kernel modules, may need reinstalling. Use the packages built for the same release, model and role.
- **Boot recovery** requires a compatible second-stage U-Boot, an original Full image and a working `xr_boot_state` volume. Check the status under **System → Reboot** in LuCI and select **Reboot to U-Boot** when available. See [daily operation and recovery](docs/xr1710g-ap-operations.en.md#daily-operation-and-recovery) for access addresses. Rebuilding the system through web recovery erases your settings.

We recommend [second-stage U-Boot 20261226](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261226) for your model. If your bootloader is compatible, you can upgrade the firmware independently. On the W1701K, 20261212 adds staged boot recovery. Web recovery in 20261128 rejects images marked for this feature.

## Builds and releases

The [build workflow](.github/workflows/xr1710g-release.yml) builds all six images from one `master` commit and the same pinned dependencies. Release tags use the date in Beijing time (`YYYYMMDD`). LuCI's **Status → Overview** page and `/etc/openwrt_release` show the version and short commit hash. Each release includes matching APKs, source archives and build manifests.

For the W1700K, use `python3 scripts/dicttech/build-local.py --variant w1700k-ap` or select `w1700k-gateway`. To build for the W1701K, select **Gemtek W1701K (UBI)** under Airoha AN7581 in `make menuconfig`, or set `CONFIG_TARGET_airoha_an7581_DEVICE_gemtek_w1701k-ubi=y` and run `make defconfig`. This target keeps the vendor first-stage bootloader. See the [local build and release guide](docs/xr1710g-releases.md) and [firmware components and defaults](docs/xr1710g-full.md).

## Upstream projects and credits

This project builds on [ImmortalWrt](https://github.com/immortalwrt/immortalwrt) and [naoki66's XR1710G port](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed). It uses [LuCI](https://github.com/immortalwrt/luci), [mt76](https://github.com/openwrt/mt76) and the [Airoha LuCI applications](https://github.com/naoki66/luci-app-airoha).

The default theme and dashboard are based on [MaoFan by huladabang](https://github.com/huladabang/luci-theme-maofan). [Our fork](https://github.com/DictXiong/luci-theme-maofan) adapts MaoFan to the Gateway and AP roles on both models and integrates wrtmesh. The firmware also includes [Glass by rchen14b](https://github.com/rchen14b/luci-theme-glass).

This repository uses [GPL-2.0-only](COPYING). Bundled components retain their own licenses.
