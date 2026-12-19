本版为 XR1710G Legacy 和 W1701K UBI 2.0 各提供 Full Gateway 与 Full AP 镜像。[查看两种角色的仪表盘](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/tree/20261219#readme)。

## 本版更新

- **局域网客户端识别**。网关和 AP 综合 DHCP、DNS 和 mDNS 信息，在 LuCI、无线历史和 Mesh 中复用客户端名称。AP 可配置局域网解析器，补充设备名称。[固件改动](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/ccd8ee0722113a5cae049b3d3cee53fbe56c2489)。
- **MaoFan 仪表盘**。识别下游有线客户端，在无线客户端列表展示频段和 SSID，使用无线站点计数统计每台客户端的流量，并计入 LAN 内通信两端的流量。[MaoFan 更新](https://github.com/DictXiong/luci-theme-maofan/compare/c790ba16a4dcc6486e8dc5b8dfc98bb6cb42f2a1...8de1ffe3feb9c6a8e8b5444889b070a4be50abbd)。
- **wrtmesh 6.5.6**。改善漫游进程启动和更新时的报告一致性，修复 Mesh 和概览页面在可选信息缺失时显示 `null` 的问题。[wrtmesh 更新](https://github.com/DictXiong/wrtmesh/compare/v6.5.4...v6.5.6) · [固件版本更新](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/6a42b1d82c8cb807aa39c7a985f3b74ec061844f)。

[与 20261217 对比](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/compare/20261217...20261219)。

## 安装与升级

1. 按机型、分区布局和角色选择 `-sysupgrade.itb`，核对 `sha256sums` 并备份设置。保留配置升级沿用现有网络设置，手动安装的 APK 可能需要用新版本重装。普通升级保留现有分区和二级 U-Boot。
2. 全新安装的网关默认由 WAN 获取 DHCP 地址，在 LAN 的 `192.168.1.1` 提供 DHCP 和 IPv4 NAT。AP 桥接所有电口，从上游 DHCP 获取管理地址。两种角色首次启动均关闭无线和漫游，请先设置管理密码。
3. 推荐按机型使用[二级 U-Boot 20261212](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261212)，已有兼容引导器可继续使用。分级启动容错和一次性「重启到 U-Boot」需要适配的引导器与持久状态卷。详见[安装、升级与恢复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261219/docs/xr1710g-ap-operations.md)。
