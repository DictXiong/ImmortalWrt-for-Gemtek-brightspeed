# XR1710G, W1700K and W1701K Full installation, upgrades and recovery

[简体中文](xr1710g-ap-operations.md) · [Full firmware and defaults](xr1710g-full.md)

Use Legacy Full (`gemtek_xr1710g`) on the XR1710G. For UBI 2.0 Full, choose `gemtek_w1700k-ubi` for the W1700K or `gemtek_w1701k-ubi` for the W1701K. Gateway and AP images for both layouts support automatic recovery with the matching [second-stage U-Boot](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/releases/tag/20261226), the original Full FIT and usable `xr_boot_state` storage. Upgrades that keep settings retain the existing network configuration. The XR1710G full-UBI layout has a separate installation path.

> [!IMPORTANT]
> Follow the [W1700K guide](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/flashing-xr1710g.md#w1700k) for its dedicated boot slot. A recovery page showing `unformatted` can still indicate a device containing stock data. The first **firmware** upload rebuilds the 439 MiB system area at offset 7 MiB, overwriting the stock system. Verify the backup of this unit’s DSD calibration data first.
>
> Second-stage U-Boot 20261212 adds staged boot recovery for the W1701K. On this model, web recovery in 20261128 rejects Full images marked for boot recovery. If you use 20261128, [upgrade the second-stage U-Boot](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/README.en.md#installation-and-upgrades) before uploading the firmware through web recovery.

## First installation

1. Isolate the device, back up critical factory partitions and existing settings, and verify the image against the matching checksums.
2. Follow the [second-stage U-Boot installation guide](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/README.en.md#installation-and-upgrades) to choose a complete slot image accepted by the installed bootloader. The first-stage bootloader stays in place. Check the exact version of the current bootloader for its upload and environment reset behavior.
3. Check the second-stage build identity on the [recovery page](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/recovery-web.md). Use the **firmware** upload target with the original Full `*-sysupgrade.itb` for the device, layout and default network role. A web rebuild replaces the system UBI contents, including settings and overlay data, and reserves state space for a supported FIT.
4. After OpenWrt starts normally, find the AP in the upstream DHCP leases or connect to a gateway at `192.168.1.1` from LAN. Check the version, network and SSH, then set management credentials. Both roles start with Wi-Fi disabled.

## Keep settings during an upgrade

While the device runs normally, use LuCI's backup and flash page or OpenWrt `sysupgrade` to keep settings. Export a backup and record additional packages. Check the selected image using `sysupgrade -T /tmp/<image-file>`. Manually installed APKs, especially kernel modules, may need to be reinstalled using builds for the new firmware.

On the first migration from an older upgrader, the **running system** performs the write. It may allocate all spare space to `rootfs_data`. After the new firmware starts normally, use `ubinfo -a` to look for a one-LEB dynamic volume named `xr_boot_state`, then verify that the current boot is confirmed.

```sh
/lib/xr-boot-recovery verify-ready >/dev/null && echo READY
```

If the volume is missing and the new firmware already runs normally, perform one more settings-preserving upgrade with the same verified FIT. The new upgrader reserves space before allocating the overlay. It preserves an existing valid state volume. If the volume exists but READY cannot be verified, check the paired second stage, the original FIT and the volume state. A normal boot can succeed before automatic recovery is enabled.

## Daily operation and recovery

| Environment | Access and next step |
| --- | --- |
| Normal OpenWrt | Use its current management address, SSH or LuCI. On a confirmed compatible boot, root can run `reboot-to-uboot` for a one-time restart into web recovery. Use Reboot on the page when maintenance is complete. |
| OpenWrt failsafe | Use a static client address such as `192.168.1.2/24`, connect directly to a usable port and use SSH at `192.168.1.1:22`. Failsafe uses a temporary SSH host key. To repair persistent settings, verify that the overlay is usable, run `mount_root`, then make the changes and reboot. |
| Second-stage U-Boot web recovery | Use DHCP or set the client to `192.168.0.10/24` and open `http://192.168.0.1/`. Select a backup or upload target on the page, or reboot without an upload. |

The [automatic recovery guide and compatibility table](https://github.com/DictXiong/Gemtek-brightspeed-chainloader/blob/20261226/docs/xr1710g-boot-recovery.en.md) cover the escalation sequence, one-shot entry and failure boundaries. OpenWrt failsafe on AP images isolates each usable port before enabling it. It attempts four ports on the XR1710G and two on the W1701K. Manual failsafe can return to the original verified standalone port after safely cleaning up a failed rescue bridge. On gateway images, connect to a physical LAN port. On the W1701K, use lan2. In either mode, automatic failsafe waits for the rescue network and local SSH before confirming readiness.

> [!WARNING]
> Failsafe accepts root SSH without a password. The U-Boot page can flash images and provides DHCP by default. Use a trusted isolated segment or a direct cable, including when deciding which network an automatically recovering device will still be connected to.
