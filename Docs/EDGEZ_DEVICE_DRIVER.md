# NE302 device-driver camera and sleep profile

Branch: `codex/ne302-device-driver-camera-sleep`.

This opt-in STM32N657/ThreadX/lwIP port uses shared device implementations from
`edgez-ai/wakaama`, branch `codex/multi-chip-device-ports`, pinned as a Git
submodule at `Custom/Common/Lib/wakaama`. The Wakaama repository owns shared
camera/sleep/watchdog objects and the STM32N6 runtime/adapter under
`examples/device/`. NE302 owns board startup, sensor power, netif gating and
radio SDK fixes. Other chip ports can reuse the same common objects.

The shared implementations originate in `edgez-ai/device-driver` (local
`EZ-CAM01`), committed revision `23d1b80d53338197035bc5d19ee4912d23e3f865`.
The Wakaama branch retains its pinned core revision `04e18bb` and adds Arm
compiler portability fixes. The device-driver checkout is unchanged.

Initialize the dependency after cloning:

```sh
git submodule update --init --recursive Custom/Common/Lib/wakaama
```

See the submodule's `examples/device/README.md` for chip-port layout and APIs.

## Build and start

Use GNU Make 4 or newer (`gmake` on macOS), the existing STM32 toolchain and
NE302 build prerequisites described in SETUP.md:

```sh
gmake app EDGEZ_DEVICE_DRIVER=1 GCC_PATH=/path/to/toolchain/bin OPT='-g0'
```

This builds a dedicated camera node: only the device and communication
services initialize/start. The normal AI/streaming/upload services and U0
power-off scheduler do not run. The camera registers without powering the
sensor, starts only for an explicit Capture, copies the encoded image into
PSRAM, then stops/deinitializes the sensor and releases its power handle.
Only pipe 1 runs; no NPU inference is requested. Debug/console and the host
MCU remain available; this is not STM32 STOP/Standby or U0-controlled power-off.

Without `EDGEZ_DEVICE_DRIVER=1`, the existing appliance profile is selected.
The build stamp includes this flag to prevent stale object reuse. The selected
Morse archive rebuilds with the WNM restoration fix before linking.

Configure HaLow with the existing serial console. Use the actual AP SSID,
password, country and IP settings; do not copy credentials between projects.
For example, after configuring `hw`:

```text
ifconfig hw init
ifconfig hw up
edgez start 192.168.1.1 NE302-001
```

Replace the address with the LwM2M server's IPv4 address on the HaLow network;
replace the endpoint with a unique device identifier. The client binds to the
HaLow interface and IP and connects by UDP to port 5683. No public server or credentials are
embedded. This initial port uses the reference's CoAP NoSec transport. It does
not implement BLE provisioning, DTLS, radar/GPS/IMU, OTA or factory storage from
the other device platforms. Starting the client is explicit and RAM-only.
`edgez stop` requests cleanup, exits WNM if necessary and closes the client;
wait for `EdgeZ device-driver stopped` before restarting it.

## Camera object 5001

| Path | Operation | Meaning |
| --- | --- | --- |
| `/5001/0/0` | Execute | Capture using the built-in sensor and hardware JPEG encoder |
| `/5001/0/1` | Read | Last successful JPEG, CoAP Block2, opaque or TLV |
| `/5001/0/2` | Read | Cached JPEG length, initially zero |
| `/5001/0/3` | Read/Write | Requested resolution, default `640x480` |
| `/5001/0/5` | Read | Cache capacity: 524288 bytes |

Supported requested sizes: `160x120`, `320x240`, `640x480`, `800x600`,
`1024x720`, `1024x768`, `1280x720`. Resolution is applied to DCMIPP pipe 1 at the next
capture. Sensor/ISP scaling and all sizes require physical validation on NE302.
The port uses the existing capture service's JPEG quality setting (currently
60), rather than VC0706 command bytes or its UART baud rate.

The cached JPEG survives sensor shutdown and failed captures. Images exceeding
the cache limit or lacking JPEG SOI/EOI markers fail. Borrowed opaque/TLV
serialization avoids copying the full image for every 256-byte Block2 request.
A new successful Capture replaces the previous image; finish reading an image
before requesting another capture. Capture is rejected during pending sleep.

## DTIM10 and WNM

Configure the **AP** for `dtim_period=10` and `wnm_sleep_mode=1`. Use a channel
and bandwidth supported by the NE302 HaLow module and local regulatory domain.
For the reference setup that was 1 MHz. This firmware does not change the AP.

The profile enables ordinary 802.11 power save, advertises a listen interval of
10 beacon units before association, and applies a 13 ms dynamic PS timeout.
A listen interval of 10 does not prove that the AP advertises DTIM10. Verify
the AP configuration or an over-the-air beacon capture separately. At a beacon
interval of 100 TU, ten beacons span 1.024 seconds.

| Path | Operation | Meaning |
| --- | --- | --- |
| `/31026/0/0` | Execute | Request one timed WNM interval, no arguments |
| `/31026/0/1` | Read/Write | Duration: 1–86400 seconds, default 60 |
| `/31026/0/2` | Read | State: idle=0, pending=1, sleeping=2, waking=3 |
| `/31026/0/3` | Read | Last result: zero, SDK status or negative errno |
| `/31026/0/4` | Read | Completed cycles |
| `/31026/0/5..7` | Read | Entry, exit and actual sleep duration in ms |
| `/31026/0/8..10` | Read | Compatibility fields: IMU wake disabled, 500 mg, 60 degrees |
| `/31026/0/11` | Read | Wake reason: timer=1 |

IMU writes are unavailable on NE302. Terminal/cold-sleep resource 12 from
later work in device-driver is not exposed here.

Execute sends its acceptance response before a two-second grace period.
Outstanding Wakaama confirmable transactions must drain within ten additional
seconds or the sleep aborts with `-EBUSY`. Peer/MID/token tracking deduplicates
retransmitted Execute commands across sleep. The lwIP core lock gates the
HaLow link output, including ARP/DHCP traffic, before negotiating WNM with
`chip_powerdown_enabled=true`. The interface and association stay up. AP
rejection restores output immediately; no disconnect fallback is used.

The WLAN HAL asserts active-low RESETn on SDK deinit. The SDK restoration path
explicitly clears the chip WNM flag re-enabled during hardware restoration,
before resuming normal traffic. Both vendored SDK source trees have this fix;
the default build selects 2.13.1/MM8108.

The client pauses Wakaama/watchdog processing while sleeping and waits on a
ThreadX thread flag with the timer deadline. IP/link expiry does not shorten
the requested interval. On exit, IP output is restored even if the AP exit
exchange fails. The connection watchdog probes registration, rebuilds the
client context and then reconnects Wi-Fi if recovery is needed. Other HaLow
management changes are rejected while WNM is active. Console stop cancels
pending sleep or wakes an active interval.

## Validation

Local validation on 2026-12-01: the MM8108/SDK 2.13.1 application linked and
produced `build/ne302_App.bin` with GNU Make 4, Arm GNU Toolchain 14.2.1 and
`EDGEZ_DEVICE_DRIVER=1 OPT=-g0`. Compiler checks also passed for modified
integration files with the profile disabled. All three native test suites
passed. The default `-g3` build exceeded available local disk space; the
`-g0` build retains the normal unoptimized code generation without debug data.

```sh
python3 tests/edgez/test_port.py
```

Native ASan/UBSan tests execute the actual camera, WNM and connection-watchdog sources with
mock hardware/AP boundaries. They cover cached/borrowed JPEG ownership, short
and long TLV headers, failed/oversized capture cleanup, WNM exclusion, duration
bounds, deferred entry, transaction drain timeout, AP rejection, full timer
retention after link loss, exit error, Execute deduplication, cancellation,
registration probing and staged recovery after an expired registration or
offline wake.

Physical acceptance is still required: capture each resolution, read all JPEG
blocks, repeat WNM cycles with AP rejection/exit failure and a sleep longer than
the registration/DHCP lease, then measure DTIM and WNM current with the debugger
disconnected. No NE302 power floor or association-retention measurement is
claimed from host tests or the nRF reference's measurements.
