本版加入 **W1700K**。XR1710G、W1700K 和 W1701K 各提供 Full Gateway 与 Full AP，共六套镜像。[查看两种角色的仪表盘](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/tree/20261227#readme)。

> [!IMPORTANT]
> W1700K 首次安装请先备份本机 DSD 校准数据，并按[分阶段安装指南](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261227/docs/flashing-xr1710g.md#w1700k)使用专用二级引导。恢复页显示 `unformatted` 时仍可能留有原厂数据。首次上传 **firmware** 会重建系统区，覆盖原厂系统。不同机型的镜像不可互刷。

## 本版更新

- **W1700K** 适配两个万兆口、两个千兆口、UBI 2.0 布局和分级启动恢复。构建时逐机型核对分区、默认角色和软件包清单。
- **无线** 更新至 Linux 6.18.68 和 mt76 r41，修正 Airoha 无线接收队列中断处理、MLO 客户端链路选择和离场处理。补扫缺失链路时跳过网络频率列表排除的信道，AP 读取不到空闲统计时会进一步确认终端是否已离开。
- **WISP 和有线网络** 改进门户登录期间的连接保持和 DNS 解析，修正无线客户端路由上联的 PPE 学习，以及部分万兆口无接收信号时的链路状态判断。
- [**MaoFan 20261227**](https://github.com/DictXiong/luci-theme-maofan/releases/tag/20261227) 更新流量记账与实时速率快照，显示未收到回复的网关探测。

[与 20261220 对比](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/compare/20261220...20261227)。

## 安装与升级

1. 按机型、分区布局和角色选择 `-sysupgrade.itb`，核对 `sha256sums` 并备份设置。保留配置升级沿用现有网络设置，手动安装的 APK 可能需要用新版本重装。普通升级保留现有分区和二级 U-Boot。
2. 全新安装的网关默认由 WAN 获取 DHCP 地址，在 LAN 的 `192.168.1.1` 提供 DHCP 和 IPv4 NAT。AP 桥接所有电口，从上游 DHCP 获取管理地址。两种角色首次启动均关闭无线和漫游，请先设置管理密码。
3. 推荐按机型使用[二级 U-Boot 20261227](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261227)，已有兼容引导器可继续使用。分级启动容错和一次性「重启到 U-Boot」需要适配的引导器与持久状态卷。详见[安装、升级与恢复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261227/docs/xr1710g-ap-operations.md)。
