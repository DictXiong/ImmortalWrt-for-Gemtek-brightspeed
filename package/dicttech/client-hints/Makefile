# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=client-hints
PKG_VERSION:=1.0.0
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only
PKGARCH:=all

include $(INCLUDE_DIR)/package.mk

define Package/client-hints
  SECTION:=net
  CATEGORY:=Network
  TITLE:=Local client names for LuCI
  DEPENDS:=+ucode +ucode-mod-fs +ucode-mod-ubus +ucode-mod-uci +ucode-mod-uloop
  DEPENDS+=+ucode-mod-rtnl +ucode-mod-resolv +ucode-mod-netaddr +rpcd-mod-luci +rpcd-mod-rrdns
endef

define Package/client-hints/conffiles
/etc/config/client_hints
endef

define Build/Prepare
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/client-hints/install
	$(INSTALL_DIR) $(1)/etc/config $(1)/etc/init.d $(1)/usr/share/ucode/client-hints
	$(INSTALL_CONF) ./files/client_hints.config $(1)/etc/config/client_hints
	$(INSTALL_BIN) ./files/client-hints.init $(1)/etc/init.d/client-hints
	$(INSTALL_DATA) ./files/*.uc $(1)/usr/share/ucode/client-hints/
endef

$(eval $(call BuildPackage,client-hints))
