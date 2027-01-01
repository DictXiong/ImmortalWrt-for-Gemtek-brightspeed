# BLE gateway development

See [configuration and MQTT topics](../../../docs/xr1710g-full.md#ble-sensors)
for use on a W1700K. The board check, UART selection, passive scanning
and BGAPI command framing live in `src/bgapi.c`. Every passive device
shares a scan window. Only a driver with an explicit GATT `read` callback
can initiate a connection to a configured address and address type.
The transport checks the opened peer before dispatching the callback.

## Add a driver

1. Implement a `struct driver` in its own source file. Use a stable lower-case
   ID and provide a manufacturer, model and array of field descriptions.
   A field key is a JSON property, MQTT discovery identifier component and
   template variable. Use short ASCII identifiers and keep units stable.
2. In `matches`, check the length of the candidate AD structure (including
   its type byte). The transport supplies the complete name and 16-bit UUID
   list from that same report. Do not retain pointers to those buffers.
   Set `model` to a static string when known and `encrypted` from the frame
   flags. The scan and status APIs and MQTT discovery use this information.
   The first accepted model stays fixed until the service restarts. Never
   treat a product code or RSSI as permission to connect.
3. Select one acquisition method. For passive data implement `decode` as
   in `src/beacon.c`. Check framing, address, encryption policy, authentication
   and object bounds before accepting a frame. Return a fixed error label
   or NULL for a valid, non-empty sample. Only new fields are merged into
   this window. Keep per-device counters separate from sample timestamps.
   The [BTHome v2 format](https://bthome.io/format/) and
   [encryption specification](https://bthome.io/encryption/) describe
   service 0xFCD2. Xiaomi MiBeacon uses service 0xFE95.
4. For GATT implement `read` and use the already verified connection. The shared `gatt_notify`
   helper discovers the service and characteristic by 128-bit UUID, validates
   the notification handle and length, and unsubscribes. Validate and decode
   values in the driver. Return NULL only for a complete sample, otherwise a
   fixed, non-sensitive error label. Add a transport helper for other GATT
   procedures.
5. Declare the driver in `gateway.h`, register it in `config.c` and add
   fixtures. The status RPC supplies the model and fields to LuCI. The MQTT
   publisher uses the same field definitions for Home Assistant measurement
   sensors. Update translations and any external driver allowlists as needed.

## Offline tests

Build all `src/*.c` with `-DTEST_PTY`, the OpenWrt target headers and
`-luci -ljson-c -lmosquitto -lcrypto`. Set `BLE_TEST_COMMAND` to the absolute binary
path or a QEMU command with the target loader, libraries and binary. Set
`MOSQUITTO` to a native broker binary if it is outside PATH. Install the OpenSSL
CLI for the temporary broker certificates. Run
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
identifies LYWSD03MMC (0x055B), LYWSD02MMC (0x16E4, 0x2542) and MJWSD06MMC
(0x55B5, 0x5BEA). The additional format references are
[Qingping](https://github.com/Bluetooth-Devices/qingping-ble),
[Govee](https://github.com/Bluetooth-Devices/govee-ble) and
[ThermoPro](https://github.com/Bluetooth-Devices/thermopro-ble).
These are offline protocol references. The package uses its own C decoders
and ships no vendor SDK or module firmware.

Test both complete and split reports, including a missing name, ambiguous
manufacturer data, truncated TLVs and changed models. Use synthetic keys for
authenticated frames. A passing replay validates the supplied bytes only.
On hardware confirm passive reception, the address type, model and fresh
measurements separately. A name supplied only by a scan response cannot
be assumed available in a passive scan.
