# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=wisp
PKG_VERSION:=1.0.0
PKG_RELEASE:=12
PKG_LICENSE:=GPL-2.0-only
PKG_BUILD_DEPENDS:=luci-base/host
PKGARCH:=all

include $(INCLUDE_DIR)/package.mk

define Package/wisp
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=WirelessAPD
  TITLE:=Routed wireless uplink manager
  DEPENDS:=+wifi-scripts +netifd +firewall4 +curl +ca-bundle +coreutils-timeout
  DEPENDS+=+ucode +ucode-mod-ubus +ucode-mod-uloop +ucode-mod-uci +ucode-mod-fs +ucode-mod-digest +ucode-mod-nl80211
endef

define Package/wisp/description
  Choose an upstream Wi-Fi network without changing local access points.
  Managed presets and local overrides are stored independently.
endef

define Package/wisp/conffiles
/etc/config/wisp_local
endef

define Package/luci-app-wisp
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=LuCI wireless uplink manager
  DEPENDS:=+wisp +luci-mod-network
endef

define Build/Prepare
endef

define Build/Configure
endef

define Build/Compile
	$(INSTALL_DIR) $(PKG_BUILD_DIR)
	$(STAGING_DIR_HOSTPKG)/bin/po2lmo ./po/zh_Hans/wisp.po $(PKG_BUILD_DIR)/wisp.zh-cn.lmo
endef

define Package/wisp/install
	$(INSTALL_DIR) $(1)/etc/config $(1)/etc/init.d $(1)/usr/libexec $(1)/usr/share/ucode/wisp
	$(INSTALL_CONF) ./files/etc/config/wisp_local $(1)/etc/config/
	$(INSTALL_BIN) ./files/etc/init.d/wisp $(1)/etc/init.d/
	$(INSTALL_BIN) ./files/usr/libexec/wisp* $(1)/usr/libexec/
	$(INSTALL_DATA) ./files/usr/share/ucode/wisp/*.uc $(1)/usr/share/ucode/wisp/
endef

define Package/luci-app-wisp/install
	$(INSTALL_DIR) $(1)/usr/lib/lua/luci/i18n $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d $(1)/www/luci-static/resources/view/network
	$(INSTALL_DATA) ./luci/usr/share/rpcd/acl.d/luci-app-wisp.json $(1)/usr/share/rpcd/acl.d/
	$(INSTALL_DATA) ./luci/usr/share/luci/menu.d/luci-app-wisp.json $(1)/usr/share/luci/menu.d/
	$(INSTALL_DATA) ./luci/www/luci-static/resources/view/network/wisp.* $(1)/www/luci-static/resources/view/network/
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/wisp.zh-cn.lmo $(1)/usr/lib/lua/luci/i18n/
endef

$(eval $(call BuildPackage,wisp))
$(eval $(call BuildPackage,luci-app-wisp))
