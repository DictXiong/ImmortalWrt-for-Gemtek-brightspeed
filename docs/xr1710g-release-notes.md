本版为 XR1710G Legacy 和 W1701K UBI 2.0 各提供 Full Gateway 与 Full AP 镜像。[查看两种角色的仪表盘](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/tree/20261220#readme)。

## 本版更新

- **访客网络设备识别**。配置访客网段和租约 DNS 后，桥接访客网络按对应的 DNS 区域查找设备名，并按所在网络校验 IP 地址和名称，减少访客设备误用 LAN 设备名称的情况。[固件改动](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/7bd3f6ef3e3af9b6fa170a3f0a539edfe297f418)。
- **MaoFan 20261220**。仪表盘、连接详情和流量统计共用设备的当前地址。终端切换到访客网络时，旧的邻居记录不再优先于当前租约。[MaoFan 发布](https://github.com/DictXiong/luci-theme-maofan/releases/tag/20261220)。
- **wrtmesh 6.5.7**。Mesh 客户端快照复用 LuCI 缓存的主机名和地址，让 Mesh 与 LuCI 更一致地呈现设备信息。[wrtmesh 发布](https://github.com/DictXiong/wrtmesh/releases/tag/v6.5.7)。
- **构建工具**。固件构建锁定已验证来源的 LLVM 22.1.3 BPF 主机工具。[LLVM 工具预发行版](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/releases/tag/llvm-bpf-22.1.3-r1)。

[与 20261219 对比](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/compare/20261219...20261220)。

## 安装与升级

1. 按机型、分区布局和角色选择 `-sysupgrade.itb`，核对 `sha256sums` 并备份设置。保留配置升级沿用现有网络设置，手动安装的 APK 可能需要用新版本重装。普通升级保留现有分区和二级 U-Boot。
2. 全新安装的网关默认由 WAN 获取 DHCP 地址，在 LAN 的 `192.168.1.1` 提供 DHCP 和 IPv4 NAT。AP 桥接所有电口，从上游 DHCP 获取管理地址。两种角色首次启动均关闭无线和漫游，请先设置管理密码。
3. 推荐按机型使用[二级 U-Boot 20261212](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261212)，已有兼容引导器可继续使用。分级启动容错和一次性「重启到 U-Boot」需要适配的引导器与持久状态卷。详见[安装、升级与恢复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261220/docs/xr1710g-ap-operations.md)。
