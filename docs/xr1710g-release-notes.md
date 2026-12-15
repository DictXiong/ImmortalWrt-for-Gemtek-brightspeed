本版为 XR1710G Legacy 和 W1701K UBI 2.0 各提供 Full Gateway 与 Full AP 镜像。[查看两种角色的仪表盘](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/tree/20261215#readme)。

## 本版更新

- **无线客户端速率**。启用 Airoha NPU 硬件卸载时，[MT7996 驱动](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/15697f008c15ee13d4d7cac2c47deb2705324c4a)也能按客户端统计收发字节。[MaoFan 20261215](https://github.com/DictXiong/luci-theme-maofan/releases/tag/20261215) 在桥接和路由模式下都用这组计数计算实时速率，MLO 多条链路合并显示。重新连接后会重新采样。
- **Mesh 对端速率**。[wrtmesh v6.5.4](https://github.com/DictXiong/wrtmesh/releases/tag/v6.5.4) 在协商速率旁显示两次采样之间的平均速率，通常间隔 30 秒。↓ 为客户端下载，↑ 为上传，包含局域网传输和链路开销。
- **Wi-Fi 7 驱动修复**。mt76 从 r7 升至 r8。回移 [OpenWrt mt76 的发送状态读取边界修复](https://github.com/openwrt/mt76/commit/2c2445659a95a09d7a00ff172d88962bb789af50)及 YYH2913/mt76 的四项修复，涉及 320 MHz 终端的 [HE160 速率回退](https://github.com/YYH2913/mt76/commit/840f2e2c1587dde631e4cab0cedbb8150a1ff4fd)、[探测维度编码](https://github.com/YYH2913/mt76/commit/965d1bb51c7af0d659b0993826595775fb9fa1da)、[波束成形矩阵列数](https://github.com/YYH2913/mt76/commit/be79ff8ed604271bc5a661aa9fbd9080d44555ae)和 [160 MHz 波束成形回退](https://github.com/YYH2913/mt76/commit/3f686f170fe29a561be3585406d4f37a0900437b)。
- **网关 [WISP 无线上联](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261215/docs/wisp.md)** 更新至 1.0.0-r13。扫描添加网络时默认可在同名接入点间切换，勾选「锁定此接入点」才会固定 BSSID。支持预览输入中的密码，有权限的 root 用户还可短时查看已保存的个人网络密码。
- **ACME 证书**。AP 和网关均内置 uacme 及简体中文 LuCI 页面。在「服务 → ACME 证书」选择颁发机构和验证方式后可启用申请，默认不申请。修复了账户注册失败后无法重试的问题。

[与 20261214 对比](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/compare/20261214...20261215)。上游基线仍为 [naoki66 的 `475b6b67`](https://github.com/naoki66/ImmortalWrt-for-Gemtek-brightspeed/commit/475b6b67ca1267cfeeb3ece414b2bd6d2530a1e1)，[wrtix v1.2.3](https://github.com/DictXiong/wrtix/releases/tag/v1.2.3) 保持不变。

## 实机测试范围

两台 XR1710G Full AP 使用[候选提交 `51f7d72`](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/commit/51f7d72ebc212a279cfaffde29df3f4a5239b93f)测试双栈、单链路、MLO 和漫游。首次尝试因 6 GHz 的 IPv4 DNS 查询超时而中止。随后完成八小时观察，64 组中 63 组通过，0 FAIL、1 BLOCKED，结果为 **INCOMPLETE**。余下一组的 2.4 GHz IPv4 HTTPS 探测及有线对照均收到 302，独立补测 17/17 项通过。

长测使用的候选版早于 ACME 更新和 wrtmesh 版本调整，未覆盖本次四份正式镜像、网关无线上联切换或证书签发。

## 安装与升级

1. 按机型、分区布局和角色选择 `-sysupgrade.itb`，核对 `sha256sums` 并备份设置。保留配置升级沿用现有网络设置，手动安装的 APK 可能需要用新版本重装。普通升级保留现有分区和二级 U-Boot。
2. 全新安装的网关默认由 WAN 获取 DHCP 地址，在 LAN 的 `192.168.1.1` 提供 DHCP 和 IPv4 NAT。AP 桥接所有电口，从上游 DHCP 获取管理地址。两种角色首次启动均关闭无线和漫游，请先设置管理密码。
3. 推荐按机型使用[二级 U-Boot 20261212](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261212)，已有兼容引导器可继续使用。分级启动容错和一次性「重启到 U-Boot」需要适配的引导器与持久状态卷。详见[安装、升级与恢复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20261215/docs/xr1710g-ap-operations.md)。
