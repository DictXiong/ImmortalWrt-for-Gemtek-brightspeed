本版为 XR1710G Legacy 和 W1701K UBI 2.0 各提供 Full Gateway 与 Full AP 镜像。[查看两种角色的仪表盘](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/tree/20261214#readme)。

## 本版更新

- **网关内置 [WISP 无线上联](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261214/docs/wisp.md)**。在 LuCI「网络 → 无线上联」里即可扫描、保存和切换 Wi-Fi。支持打开酒店认证页面、接入 802.1X 企业网，以及在有线和无线上联之间自动切换。本地网络可与 wrtix 预置的网络共存。AP 角色不启用无线上联。
- **全新安装默认使用 [MaoFan](https://github.com/DictXiong/luci-theme-maofan/releases/tag/20261214)**。仪表盘并排显示客户端的信号强度、协商速率和实时速率。保留配置升级会沿用仍可用的原主题，可在「系统 → 系统 → 语言和界面」切换。
- **[wrtmesh v6.5.3](https://github.com/DictXiong/wrtmesh/releases/tag/v6.5.3)** 在仪表盘展示 Mesh 拓扑和对端客户端，手机上可纵向查看。速率箭头以客户端为准，↓ 为下载，↑ 为上传。
- 更新至 [wrtix v1.2.3](https://github.com/DictXiong/wrtix/releases/tag/v1.2.3)，修复 LuCI 的 MLO 多射频列表和提示文字显示。

## 安装与升级

1. 按机型、分区布局和角色选择 `-sysupgrade.itb`，核对 `sha256sums` 并备份设置。保留配置升级沿用现有网络设置，手动安装的 APK 可能需要用新版本重装。普通升级保留现有分区和二级 U-Boot。
2. 全新安装的网关默认由 WAN 获取 DHCP 地址，在 LAN 的 `192.168.1.1` 提供 DHCP 和 IPv4 NAT。AP 桥接所有电口，从上游 DHCP 获取管理地址。两种角色首次启动均关闭无线和漫游，请先设置管理密码。
3. 推荐按机型使用[二级 U-Boot 20261212](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261212)，已有兼容引导器可继续使用。分级启动容错和一次性「重启到 U-Boot」需要适配的引导器与持久状态卷。详见[安装、升级与恢复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261214/docs/xr1710g-ap-operations.md)。
