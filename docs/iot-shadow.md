# Cozyla frame status over AWS IoT (device shadow)

Status: unofficial; derived from decompiling the vendor's Android app (React Native app logic plus a Kotlin MQTT layer)
and confirmed with live reads. The tool only **reads** the shadow. See [limitations](limitations.md) for what was tried
on the write side and why it is not shipped.

## Architecture

- Each frame is an AWS IoT Core "thing" named by its `deviceUid`. Its state lives in the thing's classic device shadow.
- The phone app is an IoT client. On first login it registers itself and receives a client certificate; it then connects
  with mutual TLS and reads and writes shadows.
- Registration: `POST device/register/v3` (same REST API and headers as [cozyla-api.md](cozyla-api.md)) with
  `{deviceUid, deviceName, deviceGroupName: "APP", activationCode, deviceTypeId: "Android", deviceEmailInit: false}`.
  The response contains `clientRestEndpoint`, `certificateUid`, `certificatePem` and `privateKey`. Register once and
  cache it; the tool stores it in `STATE_DIR/iot-client.json` (mode 600). The registration appears as one extra client
  in the account's device list.
  (`device/get-ssl-certificate` is a different, raw-body call and is not the registration.)
- Connection: MQTT 5 over TLS on port 443 using ALPN `x-amzn-mqtt-ca` and the client certificate. Wait for the CONNACK
  before publishing and for the SUBACK before publishing a request; otherwise messages are silently lost.
- Read: subscribe to `$aws/things/<deviceUid>/shadow/get/accepted` and `/rejected`, then publish an empty message to
  `$aws/things/<deviceUid>/shadow/get`.

## Reported state the tool uses

| Key | Meaning |
|---|---|
| `connect_status` | `"online"` while the frame is connected |
| `current_show` | `"play"` normally; `"pasue"` (the firmware's own misspelling) after a touch-pause |
| `metadata.reported.<key>.timestamp` | When that value last changed (epoch seconds) |

While the frame sleeps (its configured nightly window) it reports the same paused value, and it reports `"play"` again
when it wakes. The monitor discounts the sleep window so this is not mistaken for a stuck slideshow.

Because the shadow records when `current_show` changed, the pause duration is exact and does not depend on how often the
monitor runs. A missing reply means "unknown", never "offline".

Other reported keys include `settings` (sleep window, auto-brightness, direction), `about_device` (model, firmware
build), `channels`, `ota`, `bluetooth`, and `current_channel_show`.

## Secrets in the shadow

The reported state includes the frame's **Wi-Fi name and password in plaintext** (a gift/preset-Wi-Fi feature), account
emails, and media URLs. `iot.redact` masks these; use it for any output. Do not paste raw shadows into issues or chat.
