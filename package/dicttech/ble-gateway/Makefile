# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=ble-gateway
PKG_VERSION:=1.2.0
PKG_RELEASE:=2
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/ble-gateway
  SECTION:=net
  CATEGORY:=Network
  TITLE:=BGAPI Bluetooth LE sensor gateway
  DEPENDS:=+libopenssl +libuci +libjson-c +libmosquitto-ssl +ca-bundle +rpcd
endef

define Package/ble-gateway/conffiles
/etc/config/ble_gateway
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CPPFLAGS) $(TARGET_CFLAGS) -Wall -Wextra -o $(PKG_BUILD_DIR)/ble-gateway \
		$(PKG_BUILD_DIR)/*.c $(TARGET_LDFLAGS) -luci -ljson-c -lmosquitto -lcrypto
endef

define Package/ble-gateway/install
	$(INSTALL_DIR) $(1)/etc/config $(1)/etc/init.d $(1)/usr/libexec/rpcd
	$(INSTALL_CONF) ./files/ble_gateway $(1)/etc/config/ble_gateway
	$(INSTALL_BIN) ./files/ble-gateway.init $(1)/etc/init.d/ble-gateway
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/ble-gateway $(1)/usr/libexec/rpcd/
endef

$(eval $(call BuildPackage,ble-gateway))
