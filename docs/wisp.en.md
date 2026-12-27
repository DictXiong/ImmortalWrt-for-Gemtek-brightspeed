# Wireless uplink for travel

[中文](wisp.md)

Full Gateway on the XR1710G, W1700K and W1701K can use a Wi-Fi station as its WAN.
Local Ethernet and Wi-Fi clients keep the gateway's normal addressing, DHCP,
DNS, NAT and guest isolation. The AP role has no WAN and does not run the
uplink manager or show its page.

## Join a hotel network

1. Join your router's own network and open **Network → Wireless uplink** in
   LuCI. On a fresh gateway, use Ethernet to set the administrator password,
   set the correct country in **Network → Wireless**, enable the required
   radios and secure your local Wi-Fi first.
2. Select **Scan**, choose a band and **Add** the hotel network. You can
   enter the network manually and mark a hidden SSID.
3. Check the security type, enter the password and choose **Save and connect**.
   Use **Save** alone to keep an entry for later. Open networks default to
   manual selection. Only enable automatic connections for trusted networks.
4. If you see **Sign-in required** or **Limited connectivity**, choose
   **Open the sign-in page** and sign in through your browser. If your phone
   opens a blank sign-in window, close it, stay connected to Wi-Fi and open
   the [connectivity check](http://detectportal.firefox.com/success.txt) in your browser.
5. On departure, **Forget** the local entry or **Resume automatic selection**.
   Manual preferences and pause survive reboots.

While Wi-Fi stays associated and has an address, failed Internet checks alone
do not disconnect it. The router keeps checking connectivity without
submitting forms or accepting terms. Once online, check a site you use.

LuCI runs locally. Neither network selection nor editing requires a controller,
Nix or `openwrt-rebuild`. Images contain no upstream credentials.

### Choosing an access point

Adding a scan result fills in the access point's BSSID. **Lock to this access
point** is off by default. Saving leaves the BSSID unrestricted so the router
can choose other access points with the same SSID, for example if you change
hotel rooms.

Enable the lock to use only that BSSID. If the access point goes offline,
this entry cannot connect to another one with the same SSID. For manual
entries, enable the lock and enter the BSSID under **Advanced settings**.
Editing an existing network preserves its lock setting.

### Viewing passwords

Use the eye icon to show or hide what you are typing, including an 802.1X
password or private key passphrase.

When editing a personal network (WPA2-PSK, WPA3-SAE or mixed), leave the
password field empty and select **Show saved password**. This requires a
`root` session with write access to `luci-app-wisp-secrets`. The read-only
preview shows the effective password for just that preset or local entry.
Viewing it creates no local override.

The preview clears after 30 seconds or as soon as you select **Hide
password**, switch tabs or close the editor. The wireless uplink page never
returns saved 802.1X passwords, private keys or private key passphrases.

## Join a campus or enterprise network

Under **Network → Wireless uplink**, scan or add a network manually. Choose
**WPA2-Enterprise**, **WPA3-Enterprise** or **WPA2/WPA3-Enterprise** to match
the upstream access point. The router acts as the 802.1X client. Downstream
Wi-Fi authentication stays unchanged. Suite B 192-bit-only networks are
unsupported.

1. Select the EAP method specified by the network operator. Enter your
   identity and, if supported, an anonymous outer identity.
2. **Server trust** defaults to **System CAs**. To use a private CA, select
   **Custom CA** and upload the file over a trusted local connection.
   Certificates and private keys must be PEM or DER files up to 12 KiB each.
3. Obtain the exact DNS name on the authentication server certificate from
   the operator. Enter the full name, such as `radius.example.org`. A parent
   domain, wildcard or SSID will not work.
4. Supply the credentials below and select **Save and connect**. 802.1X runs
   before address assignment. If the upstream also requires a captive portal,
   complete that step after the router receives an address.

| Method | Credentials |
| --- | --- |
| PEAP | Password with MSCHAPv2 inner authentication |
| EAP-TTLS | Password with MSCHAPv2, PAP or EAP-MSCHAPv2 inner authentication |
| EAP-TLS | Client certificate and private key, plus a passphrase for an encrypted key |

**If you have only a username and password** for PEAP/MSCHAPv2, select
**PEAP / MSCHAPv2**, set **Server trust** to **Skip verification (insecure)**
and enter the username under **Identity** and the password under **Password**.
You can leave the anonymous identity blank. No server name or CA is needed.
The choice applies only to this uplink. TTLS and EAP-TLS also offer this
setting. EAP-TLS still requires a client certificate and key.

> [!WARNING]
> Skipping [server authentication](https://learn.microsoft.com/en-us/windows-server/networking/technologies/extensible-authentication-protocol/network-access)
> can let an impostor pose as your network. With [TTLS/PAP](https://www.rfc-editor.org/rfc/rfc5281.html#section-11.2.5)
> the tunnel endpoint can read your password. Use verification whenever
> possible. The router never disables verification after a failed check.

The active connection and saved networks show **Server verification off**
when applicable. You can adjust priority or bands without re-entering secrets.
Select **Replace 802.1X credentials** to replace the entire set when changing
an account, password, certificate or trust setting. To restore verification,
select system or custom CAs and enter the authentication server name.

For a rejected server certificate, check the exact name, CA, certificate
validity and router clock. For an 802.1X authentication failure, check both
methods and the account or client certificate.

## Selecting a route

| Mode | Policy |
| --- | --- |
| Automatic | Prefer Ethernet. Try saved networks when the link drops or after two failed wired probes. Switch back after two successful wired probes. |
| Prefer wireless | Attempt saved Wi-Fi networks even with a working cable. Ethernet remains available as a fallback. |
| Wired only | Skip automatic Wi-Fi selection. An explicit selection can still override this mode. |

**Connect** pins one network regardless of mode and automatic selection.
**Disconnect** pauses Wi-Fi until you choose **Resume wireless connections**
or select a network. A fresh standalone gateway starts on Ethernet. Managed
devices can restore the prescribed mode.

Automatic selection considers priority, configured band order and signal.
Repeated failures temporarily exclude a candidate. Supported networks include
open, WPA2-PSK, WPA2/WPA3 transition, WPA3-SAE and the enterprise modes
listed above. The 6 GHz band requires WPA3-SAE or WPA3-Enterprise.
Optional 5 + 6 GHz MLO depends on both peers, local regulations and channel
availability. The page lists the links actually associated.

AP and station share a radio on a given band. Scanning, switching or following
the upstream channel can briefly interrupt downstream Wi-Fi. Changing exits
can change the public address and interrupt existing sessions. For overlapping
subnets, select another network or renumber the LAN first. IPv6 depends on
the upstream and the gateway's existing IPv6 policy.

## Presets and local changes

- Managed presets live in `/etc/config/wisp`. Local entries, overrides and mode
  preferences live in `/etc/config/wisp_local`. Treat both files and their
  backups as secrets.
- **Disable** masks a preset on the device and discards its local changes.
  **Restore defaults** reads the latest preset. Setting a priority alone still
  allows a managed password rotation. Changing SSID, security type or BSSID
  requires fresh credentials on protected networks.
- On a standalone router, first use creates the wireless WAN interfaces and
  adds them to the existing WAN firewall zone. A WAN at the default metric of
  zero moves to 100 so that wireless can take over. Resolve interface naming,
  client-mode or firewall conflicts before enabling the manager.
- Run `ubus call wisp status` from the LAN to check the active path, IP
  addresses, link state and saved networks without exposing identities, passwords or keys.
