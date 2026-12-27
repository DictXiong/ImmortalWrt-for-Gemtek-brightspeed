include $(TOPDIR)/rules.mk

ARCH:=arm
BOARD:=airoha
BOARDNAME:=Airoha ARM
SUBTARGETS:=en7523 an7581 an7583
FEATURES:=dt dt-overlay squashfs nand ramdisk gpio

KERNEL_PATCHVER:=6.18

include $(INCLUDE_DIR)/target.mk

# The copper-only Gemtek boards do not need the legacy FE/QDMA
# and multicast exports used by AN7581 PON boards.
copper_devices := gemtek_xr1710g gemtek_xr1710g-ubi gemtek_w1700k-ubi gemtek_w1701k-ubi
ifneq ($(filter y,$(foreach dev,$(copper_devices),$(CONFIG_TARGET_airoha_an7581_DEVICE_$(dev)) $(CONFIG_TARGET_DEVICE_airoha_an7581_DEVICE_$(dev)))),)
  LINUX_KCONFIG_LIST += $(PLATFORM_DIR)/an7581/config-xr1710g
  KERNEL_CONFIG_DEPENDS += $(PLATFORM_DIR)/an7581/config-xr1710g
endif

DEFAULT_PACKAGES += \
	kmod-leds-gpio kmod-gpio-button-hotplug

$(eval $(call BuildTarget))
