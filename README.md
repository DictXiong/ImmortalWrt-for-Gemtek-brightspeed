# ImmortalWrt for XR1710G, W1700K and W1701K

[![构建](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/actions/workflows/xr1710g-release.yml/badge.svg?branch=master)](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/actions/workflows/xr1710g-release.yml)
[![最新发布](https://img.shields.io/github/v/release/DictXiong/ImmortalWrt-for-Gemtek-brightspeed?sort=date)](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/releases/latest)
[![Upstream](https://img.shields.io/badge/upstream-naoki66%20%40%20995de509-blue)](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed/commit/995de509c3cfe00c4880a7761b88cb1d964c8dbd)
[![Kernel](https://img.shields.io/badge/kernel-Linux%206.18-red)](target/linux/generic/kernel-6.18)
[![SoC](https://img.shields.io/badge/SoC-Airoha%20AN7581GT-orange)](target/linux/airoha/dts/an7581-xr1710g.dts)
[![License](https://img.shields.io/badge/license-GPL--2.0--only-green)](COPYING)
[English](README.en.md)

面向 Gemtek XR1710G、W1700K 和 W1701K 的三频 Wi-Fi 7 固件。三款机型均可构建 [Full Gateway 和 Full AP](docs/xr1710g-full.md) 镜像，内置 LuCI、Airoha 管理页，以及 zsh、Vim 和 tmux。

[**下载固件**](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/releases/latest) · [首次安装](docs/xr1710g-ap-operations.md#首次安装) · [保留配置升级](docs/xr1710g-ap-operations.md#保留配置升级) · [无线上联](docs/wisp.md)

## 本仓在[上游](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed)基础上加入的功能

- **W1700K** 使用 UBI 2.0 布局，配备两个万兆口和两个千兆口。网关和 AP 均可在 LuCI「状态 → GPS」查看[板载卫星接收机](docs/xr1710g-full.md#w1700k-gps-and-ble)的定位和卫星信号。在「服务 → 蓝牙低功耗网关」可添加[米家温湿度计](docs/xr1710g-full.md#ble-sensors)，按需启用本地采集、MQTT 和 Home Assistant 自动发现。
- 新增 **W1701K** 支持，适配 UBI 2.0 分区布局、两个 EN8811H 网口和三频无线。
- 全新安装默认使用 [**MaoFan（猫点饭）**](https://github.com/DictXiong/luci-theme-maofan) 主题。仪表盘的客户端列表同时显示信号强度、上下行协商速率和实时速率。
- 集成 [**wrtmesh**](https://github.com/DictXiong/wrtmesh)，支持有线回程下的多 AP 漫游。启用后可在仪表盘查看 Mesh 拓扑和各节点的无线客户端。
- **Full Gateway 默认内置 [WISP 无线上联](docs/wisp.md)**。在 LuCI「网络 → 无线上联」中可扫描 Wi-Fi、打开酒店认证页面或配置 802.1X。自动模式优先使用有线，断线后可切换到已保存的 Wi-Fi。
- [**wrtix**](https://github.com/DictXiong/wrtix) 支持多台设备的声明式配置管理。网关可同时使用预置的上游 Wi-Fi 和在 LuCI 本地保存的网络。
- [客户端名称](docs/xr1710g-full.md#client-names-on-an-ap-or-gateway)由 AP 和网关通过 DHCP、DNS 和 mDNS 自动识别。AP 可通过网关的 MAC 别名查询租约名称。MaoFan 支持本机备注，清空后恢复自动名称。
- Full AP 和 Full Gateway 均内置 **uacme** 和 LuCI 的「服务 → ACME 证书」页面，支持简体中文。默认不申请证书。请先选择证书颁发机构（CA）和验证方式，再启用申请。
- 支持[**分级启动容错**](docs/xr1710g-ap-operations.md#日常维护与恢复)。配合兼容的二级 U-Boot，连续启动失败后先进入 OpenWrt failsafe。若 failsafe 也无法启动，再进入 U-Boot 网页恢复。
- 修复 [**Airoha 桥接卸载**](docs/airoha-bridge-fallback-lifecycle.md) 中的端口转发状态同步和转发表（FDB）老化问题。

## MaoFan 仪表盘

**Full AP · 深色**

[![AP 仪表盘中的流量曲线、三频 Wi-Fi、Mesh 拓扑和对端客户端信号与协商速率](docs/images/maofan-dashboard-ap.png)](docs/images/maofan-dashboard-ap.png)

<details>
<summary>Full Gateway · 浅色</summary>

[![网关仪表盘中的无线上联入口、WAN 状态、NAT 类型和硬件卸载](docs/images/maofan-dashboard-gateway.png)](docs/images/maofan-dashboard-gateway.png)

</details>

## 选择固件

默认构建 XR1710G Legacy、W1700K UBI 2.0 和 W1701K UBI 2.0。请核对发布附件中的实际机型，三款镜像不能互刷。**已迁移到全盘 UBI 的 XR1710G 请勿刷入 Legacy 镜像。**

在[最新发布](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/releases/latest)中下载文件名包含下表对应标识、以 `-sysupgrade.itb` 结尾的镜像。刷机前请核对 `sha256sums` 并备份配置。

| 机型与角色 | 文件名标识 |
| --- | --- |
| XR1710G 网关 | `xr1710g-gateway-legacy` |
| XR1710G AP | `xr1710g-ap-legacy` |
| W1700K 网关 | `w1700k-gateway-ubi` |
| W1700K AP | `w1700k-ap-ubi` |
| W1701K 网关 | `w1701k-gateway-ubi` |
| W1701K AP | `w1701k-ap-ubi` |

## 首次安装与登录

从原厂系统刷入时，请先备份关键分区。按 [XR1710G](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/flashing-xr1710g.md)、[W1700K](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/flashing-xr1710g.md#w1700k) 或 [W1701K](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/flashing-xr1710g.md#w1701k) 的串口指南安装二级 U-Boot，再参照[首次安装说明](docs/xr1710g-ap-operations.md#首次安装)刷入固件。

全新安装或恢复出厂设置后，无线和漫游默认关闭。请用网线接入可信网络。

| 角色 | 接线与管理地址 |
| --- | --- |
| **网关** | WAN 通过 DHCP 获取地址。网关提供 DHCP 和 IPv4 NAT，LAN 管理地址为 `192.168.1.1`。W1700K 的 WAN 和 LAN2 为万兆口，LAN3 和 LAN4 为千兆口。W1701K 左口为 WAN，右侧黄色口为 LAN。 |
| **接入点（AP）** | 所有网口桥接，任选一口连接上游路由器，在上游 DHCP 租约表中查找管理地址。AP 不提供 DHCP 服务，也不发送 IPv6 RA。 |

两种角色的初始账号均为 `root`，密码为空，LAN 侧 SSH 端口为 `22`。首次登录后请立即设置密码，再按所在地区设置无线国家代码和加密方式，启用 Wi-Fi。

## 升级与恢复

- 在当前系统中用 LuCI 或 `sysupgrade` [**保留配置升级**](docs/xr1710g-ap-operations.md#保留配置升级)。原分区布局、二级 U-Boot 和网络设置都会保留。切换网关与 AP 角色还需调整网络配置。
- 保留配置升级时，LuCI 会沿用仍可用的主题。要切换 MaoFan 和 Glass，请打开「系统 → 系统 → 语言和界面」。
- **手动安装的 APK** 可能需要重装，尤其是内核模块。请使用同一版本、机型和角色的配套包。
- **启动容错**需要兼容的二级 U-Boot、原始 Full 镜像和有效的 `xr_boot_state` 状态卷。在 LuCI「系统 → 重启」中可查看状态，条件满足时可选择「重启到 U-Boot」。各阶段的接入地址见[日常维护与恢复](docs/xr1710g-ap-operations.md#日常维护与恢复)。通过网页恢复重建系统会清除配置。

推荐使用同机型的[二级 U-Boot 20261226](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261226)。已有兼容引导器的设备可单独升级固件。W1701K 从 20261212 起支持分级启动容错，旧版 20261128 的网页恢复会拒绝带容错标记的镜像。

## 构建与发布

[构建工作流](.github/workflows/xr1710g-release.yml)从 `master` 的同一提交和固定的依赖版本生成六份镜像。正式版标签采用北京时间的发布日期 `YYYYMMDD`。LuCI「状态 → 概览」和 `/etc/openwrt_release` 显示固件版本和提交短哈希。每版同时提供配套 APK、源码归档和构建清单。

自行编译 W1700K 可用 `python3 scripts/dicttech/build-local.py --variant w1700k-ap` 或将角色改为 `w1700k-gateway`。自行编译 W1701K 时，在 `make menuconfig` 的 Airoha AN7581 子目标下选择 **Gemtek W1701K (UBI)**，或设置 `CONFIG_TARGET_airoha_an7581_DEVICE_gemtek_w1701k-ubi=y` 后运行 `make defconfig`。该目标保留原厂一级引导。详见[本地构建与发布流程](docs/xr1710g-releases.md)和[固件组件与默认配置](docs/xr1710g-full.md)。

## 上游与致谢

本项目基于 [ImmortalWrt](https://github.com/immortalwrt/immortalwrt) 和 [naoki66 的 XR1710G 适配](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed)，使用 [LuCI](https://github.com/immortalwrt/luci)、[mt76](https://github.com/openwrt/mt76) 和 [Airoha LuCI 应用](https://github.com/naoki66/luci-app-airoha)。

默认主题和仪表盘源自 [huladabang 的 MaoFan（猫点饭）](https://github.com/huladabang/luci-theme-maofan)。[本项目维护的 MaoFan 分支](https://github.com/DictXiong/luci-theme-maofan)适配了两款设备的网关和 AP 模式，并集成 wrtmesh。固件也保留了 [rchen14b 的 Glass 主题](https://github.com/rchen14b/luci-theme-glass)。

本仓遵循 [GPL-2.0-only](COPYING)，各组件保留各自的许可证。
