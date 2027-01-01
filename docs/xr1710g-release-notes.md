🎉 **祝大家 2027 年新年快乐！** 感谢大家过去一年的使用、反馈和贡献。

XR1710G、W1700K 和 W1701K 各提供 Full Gateway 与 Full AP，共六套镜像。[查看两种角色的仪表盘](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/tree/20270101#readme)。

> [!IMPORTANT]
> W1700K 首次安装请先备份本机 DSD 校准数据，并按[分阶段安装指南](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261227/docs/flashing-xr1710g.md#w1700k)使用专用二级引导。恢复页显示 `unformatted` 时仍可能留有原厂数据。首次上传 **firmware** 会重建系统区，覆盖原厂系统。不同机型的镜像不可互刷。

## 本版更新

- **夜间关灯** 在 LuCI「系统 → LED 配置」中，可分别控制机身及无线指示灯、网口灯。支持立即关灯、恢复和跨夜定时，NTP 校时后会重新检查时段。三款机型的网口默认绿灯常亮表示已连接，橙灯随收发闪烁，拔线后双灯熄灭。已有的自定义 LED 规则优先。[查看灯光设置](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20270101/docs/xr1710g-full.md#led-control)。
- **W1700K 的 GPS 和蓝牙网关** 两种角色都可在「状态 → GPS」查看定位和卫星信号。「服务 → 蓝牙低功耗网关」支持米家、BTHome、青萍、Govee 和 ThermoPro 等[兼容传感器](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20270101/docs/xr1710g-full.md#ble-sensors)，可选 MQTT 和 Home Assistant 自动发现。采集和发布默认关闭。
- [**MaoFan 仪表盘**](https://github.com/DictXiong/luci-theme-maofan/commit/e67db1437b38e1bc150a1d58f97b40e04c87b0ea) 同步上游 v1.3.6 的移动端布局和上联识别改进，支持多 WAN 共享流量计数，修正 MLO 终端重复统计。感谢 @huladabang、@yasingf、@fly263 和 @muink 的贡献。
- **无线和漫游** 更新至 Linux 6.18.71 和 mt76 r48，修正 320 MHz 工作模式、VHT 和传统速率限制的处理，避免在未打孔的信道上强制启用前导码打孔。修复 hostapd 处理 BSS 切换请求时可能误删密钥缓存的问题。
- **网络转发** 缩短无线接收路径中持有共享锁的时间，修正 Airoha 两个 PPE 实例的出口 MTU 设置，并合入内核流表清理修复。

[与 20261227 对比](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/compare/20261227...20270101)。

## 安装与升级

1. 按机型、分区布局和角色选择 `-sysupgrade.itb`，核对 `sha256sums` 并备份设置。保留配置升级沿用现有网络设置，手动安装的 APK 可能需要用新版本重装。普通升级保留现有分区和二级 U-Boot。
2. 全新安装的网关默认由 WAN 获取 DHCP 地址，在 LAN 的 `192.168.1.1` 提供 DHCP 和 IPv4 NAT。AP 桥接所有电口，从上游 DHCP 获取管理地址。两种角色首次启动均关闭无线和漫游，请先设置管理密码。
3. 推荐按机型使用[二级 U-Boot 20261227](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261227)，已有兼容引导器可继续使用。分级启动容错和一次性「重启到 U-Boot」需要适配的引导器与持久状态卷。详见[安装、升级与恢复](https://github.com/DictXiong/ImmortalWrt-for-Gemtek-brightspeed/blob/20270101/docs/xr1710g-ap-operations.md)。
