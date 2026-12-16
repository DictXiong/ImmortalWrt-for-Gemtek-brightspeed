本版为 XR1710G Legacy 和 W1701K UBI 2.0 各提供 Full Gateway 与 Full AP 镜像。[查看两种角色的仪表盘](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/tree/20261217#readme)。

## 本版更新

- **内核与无线驱动**。Linux 从 6.18.60 更新到 6.18.66，mt76 更新至 `d51a5f8f`。新增 MT7996 在 DFS 信道可用性检查（CAC）结束后重新校准，修复 EHT 宽带波束成形的参数，并让 NPU 邮箱命令依次完成、无线停止时等待 NPU 确认。[上游基线](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed/commit/995de509c3cfe00c4880a7761b88cb1d964c8dbd) · [DFS 校准](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/6fe243b66524b972ca62b04099d59d0a41c2b80b) · [EHT 波束成形](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/380cc8d2383870177ac5cd848cfff719db255e57) · [NPU 邮箱](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/7fdbaa8d1df9b6236c0ab38ca5b45fc16226c692)。
- **Wi-Fi 7 MLO 信号**。优先使用近期活跃链路的信号样本，减少闲置链路的过时读数对客户端信号显示的影响。[信号采样改动](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/5850cb61e8270b0102d8765b0ca2d445ef4782a2)。
- **TCP 拥塞控制**。Full Gateway 和 Full AP 的本机 TCP 连接默认使用 BBR。[配置改动](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/1d8dbcabd29fc050848bc2ac1da53353c6e15976)。
- **DHCP 与保留配置升级**。dnsmasq 在系统时钟跳变后维持 DHCP 租约剩余时间。保留配置升级能识别旧版默认 `/etc/profile` 并采用新镜像的默认版本，同时避免 odhcpd 迁移改写 Full 管理的 DHCP 配置文件。[租约修复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/c6c7c3b5baa6650ac6c2b227580e42137d5efd7b) · [登录配置迁移](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/8afe448d4706569ec99506690c87c448ec1f2b12) · [DHCP 配置迁移](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/2e698cc78be97d867d38e7aea1c9f4b12b39502b)。

[与 20261215 对比](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/compare/20261215...20261217)。

## 实机测试范围

两台 XR1710G Full AP 保留配置升级到同一候选版，随后进行八小时双栈、单链路和 MLO 测试。64 组中 62 组通过，原长测判定为 **FAIL**。两项失败分别为 HTTPS 探测收到 302 和 STA DNS 检查的管理回执超时，下一轮和独立定向复测均通过。

16 次 5 GHz 受控切换后网络功能均恢复，双栈恢复耗时为 2.160–2.327 秒，超过 2 秒的体验目标。部分 6 GHz UDP 探测未收到回包，MLO TCP 测试观察到重传，原因尚未确认。现场测试范围为 XR1710G Full AP 候选版，W1701K 和网关镜像的现场表现待验证。

## 安装与升级

1. 按机型、分区布局和角色选择 `-sysupgrade.itb`，核对 `sha256sums` 并备份设置。保留配置升级沿用现有网络设置，手动安装的 APK 可能需要用新版本重装。普通升级保留现有分区和二级 U-Boot。
2. 全新安装的网关默认由 WAN 获取 DHCP 地址，在 LAN 的 `192.168.1.1` 提供 DHCP 和 IPv4 NAT。AP 桥接所有电口，从上游 DHCP 获取管理地址。两种角色首次启动均关闭无线和漫游，请先设置管理密码。
3. 推荐按机型使用[二级 U-Boot 20261212](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261212)，已有兼容引导器可继续使用。分级启动容错和一次性「重启到 U-Boot」需要适配的引导器与持久状态卷。详见[安装、升级与恢复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261217/docs/xr1710g-ap-operations.md)。
