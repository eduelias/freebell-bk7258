# freebell-bk7258

*Formerly `doorbell-bk7258-fw`.*

Open firmware for the Tuya "Smart Visual Doorbell" built on the Beken **BK7258** (board
`IP108_MAIN_V05`, Tuya product IP10B), plus the Home Assistant glue that turns it into a fully
local video doorbell: ring and motion events to a webhook, JPEG snapshots and an H.264 RTSP stream,
full-duplex two-way audio with echo cancellation over RTSP (plus the HTTP intercom), chime and
night light, battery reporting and deep sleep, optional microSD recording, and over-the-air updates. It is built on Beken's open Armino SDK (bk_idk + bk_avdk,
`release/v2.0.1`) with a handful of patches and an OV9650 camera driver.

Why: the author's unit shipped without a Tuya licence and could never be paired, and the licence
can only be issued by the OEM. Rather than e-waste it, the stock image was dumped, the board was
reverse-engineered from that image and from the bench, and TuyaOS was replaced. Status: **works,
in daily use by the author since 2026-10-03** (v0.24.0 then; v0.33.3 now). It is a one-person hobby project; read
the two sections below before you flash anything.

## Legal and safety

- Replacing the vendor firmware **voids the warranty** and **removes the device from the Tuya app
  forever** (the Tuya licence lives in the flash region this firmware does not use, but there is no
  supported way back except your own full dump).
- Brick risk is low: the BK7258's download mode lives in mask ROM and is always reachable over the
  UART header, whatever is in flash ([docs/notes/flashing.md](docs/notes/flashing.md)). OTA has no
  rollback (the bootloader installs over the running image), so since 0.28.1 the firmware protects
  itself against a bad update: after **three crash or watchdog resets in a row** it starts in
  **rescue mode** (Wi-Fi, the TCP channel and OTA only, a `rescue` webhook report; awake 30 minutes per
  wake or command, then asleep until the button, USB or 6 hours) so a fixed image can still go in over
  the air. It cannot help with a crash before the application starts or in the
  Wi-Fi/OTA path itself; then the UART is the way back. Since 0.33.1 a crash that the SDK catches (assert,
  illegal instruction, data abort) is kept in flash with its call site and stack and can be read over the air
  afterwards (`crash`, `tools/crashdecode.py --live`), so a UART is no longer needed to learn what crashed.
- The board carries a **3.7 V Li-ion pack**: do not short it, do not run it with a swollen cell,
  unplug battery *and* USB before touching the header, and keep the device mains-free as designed.
- Your stock dump contains **device-specific data** (Tuya licence, RF calibration, Wi-Fi
  credentials). Keep it private; never commit or upload it.
- Licence: Apache-2.0 ([LICENSE](LICENSE)); third-party credits in [NOTICE](NOTICE).

## Security model

This firmware is designed for a trusted home LAN behind NAT and must never be exposed to the
internet or to a network you do not trust. Everything speaks plain HTTP/TCP: the command channel on
TCP 2323 is protected only by a shared token sent in clear text; the camera, RTSP stream,
microphone (`/mic.wav`) and speaker (`/speak`) on ports 8080/554 have no authentication at all, so
any device on the same network can watch, listen or talk through the doorbell; the token-protected
`ota` command fetches an image from any HTTP URL you give it; ring/motion events are posted to a
Home Assistant webhook whose id is the only secret. Put the doorbell on an isolated VLAN with
firewall rules that allow only your Home Assistant host to reach ports 2323/8080/554, keep the
webhook `local_only`, choose a long random token and webhook id, and rotate both if they leak.
There is no secure boot, no TLS, and no protection against someone with physical access to the
UART header.

`GET /cmd` and `GET /log` (0.25) carry the same shared token as a query parameter, in clear text.
Hardening ideas (not implemented): the shared token on the camera/talk endpoints too; `/speak` and
`/mic.wav` as an opt-in (`talk on|off`); an IP allow-list for 2323/8080/554; restricting `ota`,
`/speak?url=` and the policy URL to a configured base URL.

## Hardware

| Part | Detail |
|---|---|
| Board | `IP108_MAIN_V05`, Tuya product IP10B; battery doorbell with camera on an FPC, PIR, speaker, microphone, white fill LED, blue button ring, light sensor, IR-cut coil, microSD slot |
| SoC | Beken BK7258 (BK7236 family, Tuya "T5"), 3 cores: CPU0 application, CPU1 camera/JPEG/H.264, CPU2 media minor |
| Flash | GigaDevice GD25WQ64E, 8 MB (MID 0x1765C8) |
| PSRAM | AP Memory APS128XXO-OB9, 16 MB (id 0x8D08) |
| Camera | OmniVision OV9650, 1280x720, DVP, I2C1 at 0x30 |
| Power | 3.7 V Li-ion pack, charger IC, USB-C for charging only |

**UART header**: the 4-pin header next to the battery connector, marked `5V TX RX GND`, is UART0:
BootROM download mode and the firmware's log/shell, 115200 8N1, **3.3 V logic**. Device `TX` ->
adapter RXD, adapter TXD -> device `RX`, GND -> GND, leave `5V` unconnected. A loose GND shows up as
streams of `FF`. *(`docs/img/`: add a photo of the UART header.)*

## Features

| Area | What works |
|---|---|
| Network | Wi-Fi station (credentials in the device's KV flash, auto-reconnect), JSON reports to a Home Assistant webhook: `boot`, `ring`, `motion`, `heartbeat` (5 min), `wake` (with `reason`), `test`; each carries battery, light, USB/charging, counters |
| Doorbell | button on GPIO 53 with debounce and a 10 s report rate limit; bell chime on the speaker; blue ring blinks; white night light when dark; PIR on/off, sensitivity and cooldown |
| Camera | JPEG snapshot `http://<device-ip>:8080/snapshot.jpg`, MJPEG `/stream`, H.264 720p over RTSP `rtsp://<device-ip>:554/live` (TCP/UDP, 3 clients) |
| Audio | **full-duplex two-way audio over RTSP**: a G.711 microphone track and an ONVIF backchannel into the speaker, echo cancellation and noise suppression in the SDK's voice engine (what go2rtc / Home Assistant use); plus the HTTP intercom: `POST /speak` (raw/WAV), `/speak?url=`, `/speak?tone=`, `/mic.wav`, a `/talk` browser page |
| Power | battery voltage/percent, USB and charging state, deep sleep with wake on button, PIR, USB, UART or RTC alarm; the RTC interval follows a day/night schedule (clock or light sensor) with battery derating |
| Settings | `vol` (speaker volume), a boot-time **policy pull** of a small JSON file from Home Assistant (`pwr policy`), an 8 KB RAM log (`log`, `/log`), and an authenticated `GET /cmd` so HA can run commands while the device is awake |
| Storage | optional microSD: a JPEG per ring/motion with SNTP-synced names; mounted only around saves |
| Updates | OTA over Wi-Fi from any HTTP URL (`ota`), cable-free `scripts/release.sh`; UART flashing via the ROM for the first time and as a last resort |
| Control | serial shell on UART0 and the same commands over TCP 2323 with a token (`tools/dbcmd.py`), or `GET /cmd` with the same token; the TCP log line carries the peer address |
| Development | `sim/`: a virtual doorbell with the same TCP/HTTP/webhook interfaces, pytest suite, CI |

## Quick start

Prerequisites: podman (or docker; on Apple Silicon podman needs Rosetta) and the
`bekencorp/armino-idk:1.5` image; clones of
[bk_idk](https://github.com/bekencorp/bk_idk) and [bk_avdk](https://github.com/bekencorp/bk_avdk)
at `release/v2.0.1` (`git clone --depth 1 --branch release/v2.0.1 ...`); Python 3 with `pyserial`
(plus `pillow` and `pytest` for the simulator); `ffmpeg`/`ffplay` for RTSP; `curl`; a 3.3 V USB-UART
adapter.

```bash
mkdir -p ~/.config/doorbell-bk7258 && cp scripts/env.example ~/.config/doorbell-bk7258/env   # then edit: SDK, AVDK, FW_DIR, DOORBELL_HOST, HA_URL, OTA_*
scripts/build.sh                                        # firmware build (~11 min emulated on Apple Silicon)
```

**Remote builder (optional).** The image is x86-64 only; on Apple Silicon it runs emulated. If an
x86-64 Linux box (or a WSL2 distro) with docker/podman, rsync and the two SDK clones is on your
LAN, set `REMOTE_BUILD_HOST=user@host` (and `REMOTE_BUILD_PORT`, `REMOTE_*` paths if they differ
from the defaults) and run `scripts/build-remote.sh`: it mirrors the working tree there, runs the
same `scripts/build.sh` natively and copies the images back into `FW_DIR`. `--shell` opens a shell
there; `BUILD=build-remote.sh` makes `release.sh` use it.
Author's numbers on an 8-core i7 desktop: 41 s full, 15 s incremental, versus ~11 min / ~100 s
emulated. Setup walk-through: [docs/notes/remote-build.md](docs/notes/remote-build.md).

**First flash over UART** (once; afterwards everything is OTA):

1. Unplug battery and USB. Wire the header (3.3 V adapter, no 5 V). Run `scripts/flash.sh --write`.
2. When the tool waits for the BootROM: connect the battery and press the doorbell button. A real
   power-on is the only way into the ROM window on a stock or kick-less image; pulling the battery
   does **not** power-cycle the board while USB is plugged in.
3. The tool verifies every sector and leaves the chip parked in the ROM: `python3 tools/bkreboot.py`
   boots the image and prints 30 s of log. From now on `scripts/flash.sh --write --kick` is
   hands-free (the firmware's `reboot` reopens the ROM window).

**Provision over serial** (`python3 tools/shell.py <cmd>`, or `tools/shell.py -i` for a session):

```bash
wifi set <SSID> <password>          # stored in KV, auto-connects on every boot
tok set <long-random-secret>        # enables the TCP command channel; put the same value in DOORBELL_TOKEN
hook set <ha-ip>:8123/api/webhook/<webhook-id>   # see Home Assistant below; prints "hook not set" until done
sys info                            # fw, ip, heap, reset reason, light/battery mV
```

From here on use the LAN: `python3 tools/dbcmd.py sys info`, and `scripts/release.sh` builds,
publishes the `.rbl` where `OTA_URL_BASE` serves it and runs `ota` on the device (`--no-build` to
ship the current image). Worked example with the author's addresses: `DOORBELL_HOST=192.168.2.51`,
`HA_URL=http://192.168.2.80:8123`, `OTA_URL_BASE=http://192.168.2.80:8123/local/doorbell`,
`OTA_PUBLISH="scp {rbl} root@192.168.2.80:/config/www/doorbell/"`.

## Configuration

One optional dotenv file, `~/.config/doorbell-bk7258/env` (template: `scripts/env.example`). Every
key is also honoured as a real environment variable, and CLI flags override both.

| Key | Meaning |
|---|---|
| `DOORBELL_HOST` | device IP or hostname |
| `DOORBELL_TOKEN` | TCP command token (the value given to `tok set`); or `DOORBELL_TOKEN_FILE` pointing at a file containing `TOKEN=...` |
| `SERIAL_PORT` | UART adapter (default: the first `/dev/cu.usbserial-*` or `/dev/ttyUSB*`) |
| `FW_DIR` | where built images land (default `~/data/doorbell-bk7258/firmware`) |
| `OUT` | build directory |
| `SDK`, `AVDK` | paths to the bk_idk and bk_avdk clones |
| `HA_URL` | e.g. `http://<ha-ip>:8123` (for `tools/ha_generic_camera.py`) |
| `HA_TOKEN_FILE` | long-lived HA token file (default `~/.ha_token`) |
| `OTA_URL_BASE` | HTTP base URL the *device* can fetch images from, e.g. `http://<ha-ip>:8123/local/doorbell` |
| `OTA_PUBLISH` | shell command that copies the image where `OTA_URL_BASE` serves it; `{rbl}` and `{name}` are substituted, e.g. `scp {rbl} user@ha:/config/www/doorbell/` |
| `BUILD` | which build script `release.sh` runs: `build.sh` (default) or `build-remote.sh` |
| `CONTAINER_RUNTIME` | `podman` or `docker` for the build scripts (default: podman if installed, else docker) |
| `REMOTE_BUILD_HOST`, `REMOTE_BUILD_PORT`, `REMOTE_REPO_DIR`, `REMOTE_SDK`, `REMOTE_AVDK`, `REMOTE_OUT`, `REMOTE_FW_DIR`, `REMOTE_WAKE` | remote builder for `scripts/build-remote.sh` ([docs/notes/remote-build.md](docs/notes/remote-build.md)) |

Tools: `tools/dbcmd.py [--host H] [--port P] [--token T] CMD...` (TCP), `tools/shell.py` /
`tools/serial_capture.py` / `tools/bkreboot.py` / `tools/bkwrite.py` (serial, accept `--port`),
`tools/ha_generic_camera.py` (HA config flow), `tools/audio_relay.py`, `tools/mic_raw.py`.

## Command reference

Same commands on the UART shell and over TCP 2323 (`<token> <command>` on one line; reply `ok` /
`unknown` / `denied` followed by the command's text). Settings marked KV persist in the device's
flash and survive OTA.

| Command | Forms | KV (default) |
|---|---|---|
| `wifi` | `set SSID PASS` \| `status` \| `connect` \| `clear` | ssid/pass |
| `hook` | `show` \| `set HOST:PORT/PATH` \| `test` \| `ring` \| `motion` | `db_hook` (unset) |
| `tok` | `set SECRET` \| `clear` (disables TCP 2323) | token |
| `ota` | `ota URL` (fetch `app_pack.rbl` over HTTP, install, reboot; clears the crash count) | |
| `crash` | `status` (the last crash kept in flash) \| `dump` (stack and log tail into the log) \| `clear` \| `assert` (a real `BK_ASSERT`, for testing). Decode with `tools/crashdecode.py --live`. Also runs in rescue mode | flash 0x3FA000/0x3FB000, `db_crash_seen` |
| `rescue` | `status` \| `on` (next boot in rescue mode) \| `off` (clear the crash count / leave rescue) \| `crash` (deliberate crash, for testing the protection). In rescue mode only `rescue`, `ota`, `reboot`, `wifi`, `hook`, `tok`, `crash`, `log` run | `db_crashes`, `db_rescue` |
| `sys` | `info` (fw, uptime, ip, heap, reset reason, light/battery mV) | |
| `reboot` | reset the SoC; the ROM download window is reachable right after | |
| `ring` | `test` \| `dark MV` \| `chan ADC` \| `fx on\|off` (chime + LEDs on a press) | `db_dark_mv` (1000), `db_light_chan`, fx on |
| `led` | `white\|ring on\|off\|auto` (manual override / release) | |
| `night` | `auto on\|off` \| `ring on\|off` \| `hyst MV` \| `status` | `db_night_auto` (on), `db_night_ring` (on), `db_night_hyst` (400) |
| `pir` | `on\|off` \| `sens 0-3` \| `cooldown MS` \| `status` | `db_pir_on` (on), `db_pir_sens` (1), `db_pir_cd` (10000) |
| `motion` | `test` (simulated PIR edge through the ISR path) | |
| `pwr` | `status` \| `sleep on\|off` \| `sleep force on\|off` \| `idle S` \| `wake_pir on\|off` \| `snap_min M` \| `sched DAY_START DAY_END DAY_MIN NIGHT_MIN` \| `sched off\|on` \| `policy URL\|auto\|off\|pull` \| `sleepnow` \| `chan ADC` \| `ratio PCT` | `db_pwr_sleep` (off), `db_pwr_force` (off), `db_pwr_idle` (60), `db_pwr_wpir` (off), `db_pwr_snap` (0, used with `sched off`), `db_pwr_sched` (07:00 22:00 15 60), `db_pwr_policy` (auto), `db_pwr_bchan` (15), `db_pwr_bratio` (200) |
| `vol` | `vol [0-100]` (speaker volume: chime and talk `gain auto`, linear onto DAC gain 0..0x1c; `spk cfg gain N` stays a raw override, `spk cfg gain auto` releases it) | `db_vol` (100) |
| `log` | `log [N]` (last N bytes of the 8 KB RAM log, N <= 600) \| `stat` | |
| `cam` | `open [W H] [h264]` \| `close` \| `stat` \| `mode auto\|jpeg\|h264` \| `settle [N [MS [PCT]]]` (exposure settle gate: frames / cap / stable-size %) \| `fov [crop\|full]` (crop = the 1280x720 window, full = all 1024 rows of the sensor = its whole field of view, 5:4, same frame rate) \| `win [ROWS]` (crop only, 0-304: how far below the top of the sensor the 1280x720 window starts; the stock table reads the top rows, so the wall-mounted frame is mostly sky) \| `scene auto\|day\|night\|stock` (sensor scene hint at open) \| `exp [0-11\|16-26]` (day start exposure 1 << (N-1) rows, 0 = from the light sensor; 16-26 = manual 1 << (N-16) rows for 1 s, then AEC) \| `ircut day\|night` (pulse the IR-cut coil) \| `snap HOST PORT` \| `probe [PWR_PIN ...]` \| `probe scan` \| `probe rails on\|off` \| `probe bb SCL SDA` (the `probe` forms need a bring-up build, `DOORBELL_BRINGUP 1`) | `db_cam_mode` (auto), `db_cam_settle` (16 4500 4), `db_cam_fov` (crop), `db_cam_win` (0), `db_cam_scene` (auto), `db_cam_exp` (0), `db_ircut` (last pulse) |
| `rtsp` | `on\|off` \| `status` \| `port N` \| `q IMB PMB` \| `idr` | on/off (off), port (554), q (120/24) |
| `spk` | `tone [HZ] [MS]` \| `play beepa\|beepb\|bell\|ADDR LEN` \| `net HOST PORT` \| `stop` \| `pa PIN\|off` \| `cfg [chl L\|R\|LR] [mode diff\|se] [gain N] [rate HZ] [clk xtal\|apll]` | gain 0x1c, PA 46 |
| `mic` | `level [MS] [HZ]` \| `rec MS HOST PORT` \| `cfg [mic 1\|2\|both] [mode diff\|se] [gain N] [chl L\|R\|LR] [rate HZ] [clk xtal\|apll]` | |
| `talk` | `status` \| `gain N\|auto` \| `micgain N` \| `max S` \| `stop` \| `aec on\|off` \| `vocmic N` \| `voc on\|off` | `db_talk_gain` (auto), `db_talk_micgain` (0x3f), `db_talk_max` (30), `db_talk_aec` (on), `db_voc_mic` (0x3f) |
| `sd` | `status` \| `reset` (close the breaker, see CHANGELOG 0.33.2) \| `mount` (pins the card mounted) \| `umount [keep]` \| `format [TOKEN]` \| `ls [DIR] [SKIP]` \| `save [EVENT]` \| `auto on\|off` \| `keep S` \| `pre FLAGS [GAP_MS]` \| `pwr PIN\|none` \| `power on\|off` \| `probe [cmd\|pins\|lines\|regs]` \| `ntp HOST` \| `tz RULE\|MIN` (local time with daylight saving: a POSIX TZ rule such as `CET-1CEST,M3.5.0,M10.5.0/3`, or a fixed offset in minutes east; Home Assistant's policy file sends its own zone) \| `time EPOCH` \| `sync` | `db_sd_auto` (on), `db_sd_keep` (30), `db_sd_pre` (0,10), `db_sd_pwr` (none), `db_sd_ntp` (pool.ntp.org), `db_sd_tz` (0) |
| `pin` | `all` \| `mux` \| `dump` \| `get N` \| `in N [up\|down\|none]` \| `hiz N` \| `out N 0\|1` \| `raw N HEX` \| `blink N [count]` \| `watch SECONDS` (refuses 10/11) | |
| `adc` | `adc CHANNEL` (one calibrated SARADC reading) | |
| `mem` | `mem HEXADDR [N<=16]` (raw 32-bit reads; a bad address faults). Bring-up builds only (`DOORBELL_BRINGUP 1`) | |

Report JSON (every event):

```json
{"event":"ring","fw":"0.25.0","ip":"<device-ip>","mv":3068,"light_mv":812,"uptime_s":5121,
 "motion_count":4,"ring_count":1,"pir_on":1,"pir_sens":1,"batt_mv":3940,"batt_pct":78,"usb":0,"charging":0,
 "sleep_min":15,"wake_pir":1,"reset":4}
```

plus `"reason":"button|pir|usb|uart|rtc|gpioNN"` on `wake`, and `"policy":"applied|none|error","policy_rev":"<rev>"`
on `boot` (the result of the policy pull, see below). `sleep_min` is the RTC interval the next sleep
will use; `wake_pir` is the effective PIR wake (0 when the battery derating forced it off); `reset` is
the SDK reset reason of this boot (0 power-on, 1 reboot, 3/4 deep-sleep wake by GPIO/RTC, 0x10 NMI
watchdog; crash codes hold automatic sleep off for 10 minutes).

### HTTP and RTSP endpoints

| Endpoint | What |
|---|---|
| `GET :8080/` | one-line status page (`503 camera not open` until the first camera request) |
| `GET :8080/snapshot.jpg` | latest JPEG (opens the camera on demand, ~1 s for the first frame) |
| `GET :8080/stream` | MJPEG (`multipart/x-mixed-replace`); 503 while an RTSP client plays |
| `POST :8080/speak` | play raw s16le 8 kHz or a PCM WAV; replies after playback |
| `GET :8080/speak?tone=HZ&ms=MS` / `?url=http://...` | test tone / fetch and play a WAV |
| `GET :8080/mic.wav[?seconds=N]` | mono WAV from the microphone, live or N seconds (16 kHz; 8 kHz while an RTSP audio session is live) |
| `GET :8080/talk` | browser page for listen / tone / upload / URL |
| `GET :8080/cmd?t=TOKEN&c=COMMAND` | run any shell command (URL-encoded) and return its reply as `text/plain`; `403` without the right token (and when no token is set), `404` for an unknown command |
| `GET :8080/log?t=TOKEN` | the whole 8 KB RAM log (this firmware's own `os_printf` lines) as `text/plain` |
| `rtsp://<device-ip>:554/live` | `track0` H.264 720p, `track1` PCMA/8000 microphone, `track2` PCMA/8000 ONVIF backchannel into the speaker (advertised to clients that send `Require: www.onvif.org/ver20/backchannel`, as go2rtc does); `rtsp on` first, TCP transport recommended. The audio tracks run the SDK voice engine with AEC ([docs/notes/audio.md](docs/notes/audio.md)); `tools/rtsp_backchannel.py` is a test client |

## Home Assistant

1. Create the webhook automation with your own random `<webhook-id>` and a Text helper for the
   last report; `hook set <ha-ip>:8123/api/webhook/<webhook-id>` on the device.
2. Add a *Generic Camera*: still `http://<device-ip>:8080/snapshot.jpg`, stream
   `rtsp://<device-ip>:554/live`, RTSP transport `tcp` (UI or `tools/ha_generic_camera.py`). HA's
   go2rtc picks up the microphone track and the backchannel by itself; the HA frontend plays the
   audio (listen only), go2rtc's UI or the WebRTC custom card talk back.
3. Install the package (notify group with your phones, battery/light sensors, low-battery alert).
4. Optional: the talk scripts (`script.doorbell_say` via HA TTS, `script.doorbell_play`), which
   need a token file on the HA host and `doorbell_tts_wav.py` in `/config`.
5. Optional: use `/config/www/doorbell/` as the OTA image host.
6. Settings from HA (fw 0.25): seven input helpers (volume, PIR sensitivity, PIR wake, day/night
   wake interval, dark threshold, night light) are written to `/config/www/doorbell/policy.json`
   by `doorbell_policy.py`; the device fetches that file on every boot (`pwr policy`, default URL
   `http://<hook host>:<hook port>/local/doorbell/policy.json`) and applies the whitelisted keys
   through its own commands, so a sleeping doorbell picks up changes at its next wake. While it is
   awake, `rest_command.doorbell_cmd` applies them at once over `GET /cmd`. The boot report says
   `policy: applied` with the file's `rev`.

Step-by-step instructions, the sanitized YAML and the helper script:
[docs/homeassistant/](docs/homeassistant/README.md).

## Pin map

| GPIO | Function | Notes |
|---|---|---|
| 0, 1 | camera I2C1 SCL/SDA | sensor at 0x30 |
| 2, 3, 4 | SD CLK / CMD / DAT0 | SDIO 1-bit, SDK pin group 1; the slot is powered from the camera supply (GPIO 28), so the card is mounted with the camera open |
| 5 | camera-related rail | cut on camera close; exact function unverified |
| 6 | SD card detect | input with pull-up, 0 = card inserted (was wrongly listed as SD power until 0.24.1) |
| 7 (ADC9) | regulated rail sense | reported as `mv` |
| 8 (ADC10) | unknown | 0.30 V, stable; unverified |
| 9 | sensor/LED rail enable | active high |
| 10, 11 | UART0 | console, never touch |
| 12 (ADC14) | light sensor | ~700 mV lit, ~2100 mV dark; higher = darker |
| 13 (ADC15) | battery voltage | x2 divider. Not the SD power despite the stock SDK glue driving it as `SDCARD_LDO_CTRL_GPIO` (checked 0.24.3); never driven by this firmware unless `sd pwr 13` is set |
| 15 | charging status | from the shipped firmware; polarity unverified |
| 19 | USB present | from the shipped firmware; polarity unverified (follows the internal pull on the bench) |
| 24 | PIR output | rising edge, 2-4 s hold |
| 25, 26 | PIR sensitivity bit 0 / 1 | |
| 28 | camera power enable | active high; also powers the light sensor |
| 44 | white fill LED | active high (night light) |
| 45 | blue button ring LEDs | active high |
| 46 | speaker amplifier enable | active high |
| 50 | PIR enable | active high |
| 52 | camera PWDN/RESET | pulsed low-high-low before open |
| 51 | second key (stock firmware) | not wired on this board; parked input + pull-up |
| 53 | doorbell button | active low, pull-up; the same line keys the on-board 433 MHz chime transmitter, so it must never be driven (SDK patch 0010 fixes the boot pin map that did) |
| 54, 55 | IR-cut filter coil | day / night pulse; unused by this firmware |

Unmapped: the IR illuminator above the lens. Method and raw observations:
[docs/notes/pin-mapping.md](docs/notes/pin-mapping.md).

## Virtual device

`sim/virtual_doorbell.py` is a software stand-in for the board: the same TCP command channel, HTTP
routes (synthetic 720p frames, talk endpoints) and webhook JSON, with the firmware's reply strings,
PIR cooldown, night-light arbiter, sleep/wake cycle, OTA version bump and KV persistence modelled.
`python3 sim/virtual_doorbell.py` (token `sim`), then `python3 tools/dbcmd.py --host 127.0.0.1
--token sim sys info`; `python3 -m pytest sim/tests` runs the suite (also in CI). Details:
[sim/README.md](sim/README.md).

## Repository layout

| Path | What |
|---|---|
| `src/` | the application. Startup and power hooks: `app_main.c`; `cmd.c` (command channel, dispatcher, command table), `net.c` (Wi-Fi, webhook reports, button/PIR events, OTA), `camera.c` + `cam_http.c` (camera lifecycle, HTTP server), `audio_engine.c`, `ringfx.c` (light sensor, ring effects), `board_io.c` (GPIO/ADC/KV helpers, `pin`/`adc`), `bringup.c` (board-mapping tools, only with `DOORBELL_BRINGUP`), `night.c`, `pir.c`, `power.c`, `rtsp.c` (H.264 + audio tracks), `audio_voc.c` (SDK voice engine with AEC), `talk.c`, `sdcard.c`, `policy.c` (policy pull, `vol`, RAM log, `/cmd`); `app_internal.h` is what the modules share, `version.h` / `features.h` the build-time settings; `vendor_flash*.{c,h}` are Beken's partition table (see NOTICE) |
| `src/board.h`, `src/boards/` | the board profile: every GPIO, ADC channel and divider ratio (`boards/ip108_main_v05.h`). Another board = another profile, selected with `-DDOORBELL_BOARD_HEADER='"boards/<board>.h"'`; `DOORBELL_BRINGUP 1` in `features.h` adds the probe tools for mapping it |
| `project/` | the bk_avdk project the build compiles `src/` in: CMake, Kconfig per core, partition table |
| `patches/`, `patches-avdk/`, `avdk-overlay/` | changes to bk_idk / bk_avdk, applied by the build scripts ([docs/notes/sdk-patches.md](docs/notes/sdk-patches.md)); the OV9650 driver lives in the overlay |
| `scripts/` | `build.sh`, `build-remote.sh`, `flash.sh`, `release.sh`, `env.example` |
| `tools/` | host-side Python: ROM flasher (`bkwrite.py`, `bkread.py`, `bkdump.py`, `bkreboot.py`, `linkcheck.py`), serial (`shell.py`, `serial_capture.py`), LAN (`dbcmd.py`, `smoke.py`: read-only before/after snapshot of a device, for checking an OTA), HA (`ha_generic_camera.py`), RTSP two-way audio test client (`rtsp_backchannel.py`), audio and pin-mapping helpers |
| `sim/` | virtual doorbell + tests |
| `formal/` | Lean 4 proofs of pure firmware logic: RTSP length check, ring limiter, rescue flags, battery curve, epoch to date ([formal/README.md](formal/README.md)) |
| `docs/homeassistant/` | HA automation, package, TTS helper, policy file writer, setup guide |
| `docs/notes/` | technical notes: [flashing](docs/notes/flashing.md), [camera](docs/notes/camera.md), [gpio-irq](docs/notes/gpio-irq.md), [pir](docs/notes/pir.md), [audio](docs/notes/audio.md), [night-light](docs/notes/night-light.md), [power](docs/notes/power.md), [sdcard](docs/notes/sdcard.md), [pin-mapping](docs/notes/pin-mapping.md), [sdk-patches](docs/notes/sdk-patches.md), [bench-setup](docs/notes/bench-setup.md), [remote-build](docs/notes/remote-build.md) |
| `docs/testplans/` | per-feature test plans with measured results ([index](docs/testplans/README.md)) |
| `CHANGELOG.md` | per-version summary |

## Known issues

- **Frame rate follows the sensor**: about 9 fps in daylight (0.27: the day scene turns the
  OV9650 night mode off, so the rate no longer sags in dim daylight), about 3 fps in the dark
  (night scene = the shipped configuration, whose night mode halves the rate as exposure grows).
  RTSP probes take 5-11 s and HA's still-from-stream is marginal, which is why the camera entity
  keeps the still URL.
- **White LED flash at reset**: the white LED (GPIO 44) lights briefly on every reset, before the
  firmware runs and configures the pin; cosmetic, cause not investigated.
- **Camera close + quick reopen wedge**: fixed in v0.22.1-0.22.3 by power-cycling the camera rails
  on close; if you still see a silent camera, `cam probe rails off` then `on` recovers it.
- **Deep sleep is partly verified**: RTC wake, idle sleep and the button wake are tested; PIR and
  USB wake and the USB/charging polarity are pending ([docs/notes/power.md](docs/notes/power.md)).
  Since 0.25.0 GPIO 19 (USB present) is pulled down through the sleep so a charger gives a clean
  rising edge; unverified until a charger is at hand. Sleep is off by default.
- **Battery ADC is bimodal** (about 2.5 % swing under load): calibrate `pwr ratio` against a meter.
- **Amplifier click**: the DAC now starts on zeros before the PA; a residual click is possible and
  was not measurable on the bench.
- **microSD**: verified with one 32 GB card (FAT). The slot is on the camera supply and the SDK's card
  init only works with the camera open, so every save brings the camera up first and the card is
  mounted only around saves ([docs/notes/sdcard.md](docs/notes/sdcard.md)).
- `/snapshot.jpg` right after an RTSP session can return the previous JPEG once.

## Contributing and credits

Issues and pull requests are welcome, in particular reports from other IP10B/IP108 boards (pin
differences, sensor variants), a photo for `docs/img/`, and the hardening items above. Keep
hardware-touching changes behind a test plan like the ones in `docs/testplans/`; the simulator
suite must stay green, and so must `lake build` in `formal/`. Built on Beken's Armino SDK and AVDK; the OV9650 driver follows Beken's
`dvp_ov2640.c` and programs the sensor configuration the shipped firmware uses. Full credits and
licences of the included third-party files: [NOTICE](NOTICE).

## Licence

Apache License 2.0, copyright 2026 Eduardo Elias Saleh. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
