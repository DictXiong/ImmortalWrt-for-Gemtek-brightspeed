# BLE gateway development

See [configuration and MQTT topics](../../../docs/xr1710g-full.md#ble-sensors)
for use on a W1700K. The only supported sensor in this version is the stock
LYWSD03MMC. The board check, UART selection and BGAPI command framing live
in `src/bgapi.c`. Scanning only matches advertising structures. Polling uses
the exact configured address and address type and checks the opened peer.

## Add a driver

1. Implement a `struct driver` in its own source file. Use a stable lower-case
   ID and provide a manufacturer, model and array of field descriptions.
   A field key is a JSON property, MQTT discovery identifier component and
   template variable. Use short ASCII identifiers and keep units stable.
2. Match an individual length-checked advertising structure in `matches`.
   Never treat a product code or an RSSI reading as permission to connect.
3. In `read`, use the already verified connection. The shared `gatt_notify`
   helper discovers the service and characteristic by 128-bit UUID, validates
   the notification handle and length, and unsubscribes. Validate and decode
   values in the driver. Return NULL only for a complete sample, otherwise a
   fixed, non-sensitive error label. Add a transport helper for other GATT
   procedures. Broadcast-only sensors would also need a passive collection path.
4. Declare the driver in `gateway.h`, register it in `config.c` and add
   fixtures. The status RPC supplies the model and fields to LuCI. The MQTT
   publisher uses the same field definitions for Home Assistant measurement
   sensors. Update translations and any external driver allowlists as needed.

## Offline tests

Build all `src/*.c` with `-DTEST_PTY`, the OpenWrt target headers and
`-luci -ljson-c -lmosquitto`. Set `BLE_TEST_COMMAND` to the absolute binary
path or a QEMU command with the target loader, libraries and binary. Set
`MOSQUITTO` to a native broker binary if it is outside PATH. Run
`python3 tests/test_gateway.py`. The suite creates private temporary
directories, uses pseudo-terminals and starts a loopback-only test broker.
The production binary has no environment override for the UART or secrets.

For the browser test, install Playwright and Chromium or set
`PLAYWRIGHT_MODULE` and `BROWSER_EXECUTABLE`. Run
`node tests/luci.cjs /path/to/luci-base/htdocs/luci-static/resources`.
The optional second argument is the installed BLE view JavaScript. All RPC
responses are synthetic. The test loads the actual LuCI form and UCI code.

The transport is based on the [Silicon Labs Bluetooth API](https://github.com/SiliconLabs/gecko_sdk/blob/v4.1.3/protocol/bluetooth/inc/sl_bt_api.h).
The [Xiaomi BLE product catalog](https://github.com/Bluetooth-Devices/xiaomi-ble)
identifies product 0x055b. No vendor SDK or module firmware is bundled.
