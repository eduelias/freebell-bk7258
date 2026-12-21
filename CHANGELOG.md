# Changelog

Versions are the `FW_VERSION` in `src/version.h` (`project/main/app_main.c` before 0.28; also in every
report JSON and in `sys info`). Dates are 2026 unless stated; most of this was written between 2026-10-01 and
2026-10-03.

## 0.34.0
Local time with daylight saving, and a clock that is right right after every wake, for anyone using the
firmware (not only with Home Assistant).

- **`sd tz` takes a POSIX TZ rule** (`src/wallclock.c`), e.g. `CET-1CEST,M3.5.0,M10.5.0/3` for
  Amsterdam: the same string glibc uses and the last line of every tzfile
  (`tail -1 /usr/share/zoneinfo/Europe/Amsterdam`). Local time (SD file names, FAT stamps, the power
  schedule's day/night by clock) switches at the zone's own daylight-saving dates. A plain number is
  still the old fixed offset in minutes east (`sd tz 60`); the stored value keeps working. The author's
  device had `120` (summer time) since October, so its schedule ran an hour early all winter.
- **Home Assistant sends its zone.** `doorbell_policy.py` adds `"tz"` to `policy.json`: HA's time
  zone (Settings > System > General) turned into its POSIX rule from the tzfile, so a policy pull sets
  `sd tz` with nothing typed on the device. Re-run the policy writer once after updating the script.
- **The clock comes from Home Assistant too.** The Date header of the boot-time policy reply sets the
  clock when SNTP has not (yet): right after every wake instead of 15 s later, and at all on a doorbell
  that is firewalled to its HA host as the security notes advise (SNTP to pool.ntp.org then never
  answers; `sd ntp <router-ip>` is the other way out). SNTP still wins once it answers.
- `wc_civil()` moved from sdcard.c to wallclock.c. `sim/tests/test_wallclock.py` compiles the C on the
  host and checks it against the tz database (13 zones incl. southern-hemisphere, 30-minute and
  negative-time rules, 2027-2037, every transition) and Python's HTTP dates; the simulator's port of
  the rule is checked against the same data.

## 0.33.3
- **The first ring after boot is reported.** The 10 s report limiter started at 0, so a press in the
  first 10 s of uptime played the chime but sent no webhook (a visitor whose approach woke the device by
  PIR, or any press right after a reboot or OTA). It starts at `0 - 10001` now.
- **`rescue off` (and every OTA) clear a `rescue on` of the same boot.** `rescue_clear()` cleared
  `db_rescue` only when the running boot had been forced, so `rescue on` then `rescue off` said "cleared"
  and the next boot was rescue mode anyway. `rescue_unclear()` (a failed OTA) puts the flag back as it was.
- **`formal/`: Lean 4 proofs** of the RTSP length check (0.33.0), the ring limiter, the rescue flags,
  `batt_pct` and `sd_civil`; new CI job `formal`. `sim/tests/test_contract.py` fails when the C the
  models copy changes. The simulator follows both fixes, with a test for each.

## 0.33.2
The microSD slot is flaky, so the firmware now stops touching a card that keeps failing, and stays away from
it when it could be what crashed the device. Nothing else changes; photos still go to the card while it works.

- **Breaker** (`src/sdcard.c`). Two automatic saves that give up in a row (each is the whole retry chain of
  four mounts), a crash while the card was in use, or an SD job hung in the SDK for 45 s open it. While it is
  open a ring or motion event does not queue a job, open the camera, clock the SDIO bus or power-cycle
  anything: it is a counted drop (`breaker open`). The reports say `"sd":"tripped"`. It is kept in KV
  (`db_sd_trip`, `db_sd_fails`) because every deep-sleep wake is a fresh boot. It closes with `sd reset`,
  a manual `sd mount` or `sd save` that works, a card taken out and put back, or a boot with an empty slot.
- **A crash with the card in use opens it.** The crash record has a flags word (`sd_crash_flags()`: card
  mounted, present or powered; an SD job running); at the next boot a new record with the bit set opens
  the breaker (`BREAKER OPEN: crash #N while the card was in use`). The `crash` event carries `c_sd`.
  Records written by 0.33.1 are not read any more (the record layout changed).
- **The camera no longer pulls the card's supply from under it.** The card shares the camera supply, and
  every camera close (a live view starting, a snapshot switching the mode, an RTSP release) cut it, also in
  the middle of a FatFs write or an SDIO transfer, where the SDK has waits without a timeout. Before the
  supply drops the card is now unmounted first; if an I/O is in flight and the file-system lock does not
  come free within 2 s, the card is marked lost and dropped before its next use.
- **`f_close` is checked.** The directory entry and the FAT are written there; a failure was ignored and the
  save counted as done.
- `sd status` shows the breaker line; `sd reset` closes it. The simulator models all of it
  (`sim sd fail|ok`, `sim card in|out`) with `sim/tests/test_sd_breaker.py`.

## 0.33.1
A crash can be read over the air. The doorbell crashed with reset code 0xe (a failed assert) five times in
an evening and the cause was only on the UART, which is not worth a cable for a device that sits on a door.

- **Crash recorder** (`src/crashlog.c`, SDK patch `0014-crash-record-hook.patch`). The SDK calls a weak
  `bk_crash_record()` on every crash-type reset it raises itself: a failed `BK_ASSERT`, an illegal
  instruction, a data abort. The firmware writes the reset reason, the call site (`pc`, `ra`), 64 words of
  the stack, the task name, the heap and the last 1.2 KB of the RAM log into one of two spare flash
  sectors (0x3FA000 and 0x3FB000, the end of the `usr_config` partition: blank in the stock image, unused, and the
  only kind of flash the SDK driver lets the application write; the older one is
  erased next, so a write cut short by the watchdog never loses the previous record). A watchdog bite and
  a supply dip leave nothing: no code runs then.
- **After the reboot** the record is printed into the RAM log (`log`, `GET /log?t=TOKEN`) and the
  reporter sends one `crash` event to Home Assistant (`c_pc`, `c_ra`, `c_reason`, `c_task`, `c_seq`,
  `c_fw`, `c_up_s`; the keys sort before `charging` so the 255-character helper keeps them). Rescue mode
  sends it after its `rescue` report. The record stays in flash until a newer one replaces it.
- **`crash` command**: `crash` (summary), `crash dump` (stack and log tail into the log), `crash clear`,
  `crash assert` (a real `BK_ASSERT`, for testing). `crash` and `log` also run in rescue mode.
- **`tools/crashdecode.py`** turns the addresses into `function+offset (file:line)` with the `app.nm` that
  `scripts/build.sh` now keeps next to every image (`doorbell-fw_<ver>_app.map.gz`, the linker map with every
  function and its size, static ones too; `app.nm` has the global symbols only):
  `python3 tools/crashdecode.py --live` (runs `crash dump` and `GET /log` over the LAN), or on a saved log,
  or on the `c_pc`/`c_ra` of the Home Assistant event (`--pc`, `--ra`).
- Version `0.33.1`; the 0.33.0 changes below are unchanged.

## 0.33.0
Battery and lock-out fixes after a week in which the doorbell never slept (2026-11-16 to 23: a charge
lasted three days instead of about five weeks), and the audit that followed. Nothing here changes a
command or a setting.

- **A crash boot no longer turns sleep off for good.** `power_init()` set a flag after any crash-type
  reset and nothing cleared it, so one such boot (seen around plugging and unplugging the charger) kept
  the device awake until the battery was empty, and Home Assistant could not see why. Now a crash boot
  holds automatic sleep off for 10 minutes. Every report carries `"reset":CODE` (the SDK reset reason),
  and `pwr status` and the boot log show it in hex.
- **Never awake for good on battery.** 30 minutes after a boot or a USB unplug the device sleeps
  whatever still claims to be busy (`[pwr] sleeping (max awake)`); only an OTA is never cut. A live view
  on battery therefore ends after 30 minutes. A button press and `pwr sleep on` restart the 30 minutes
  (a ring late in a long session is not cut); motion does not. A sleep by the cap uses an RTC interval
  of at least 180 minutes, so a poller does not get a fresh 30 minutes at every timed wake. The paths that could hold it awake are fixed as well:
  an RTSP client that is not playing is dropped after 75 s without a request (only UDP sessions were),
  the MJPEG `/stream` ends after 10 s without a frame (it looped for ever once the camera went to H.264),
  `/speak` has an overall deadline of `talk max` + 5 s, and a sleep sequence that hangs is rebooted by
  the heartbeat task after 60 s.
- **A timed wake is short.** The 120 s boot hold applied to every RTC wake: about 70 wakes a day at
  two minutes each for a few seconds of work. After a timed wake the hold is 30 s and the idle time
  20 s until a press or motion (`pwr status`: `idle 60 s (timed wake: 20)`). Button, motion, power-on,
  reboot and OTA boots keep the 120 s hold and the `pwr idle` setting.
- **Unplugging USB no longer starts the sleep sequence in the same second.** The idle timer was long
  expired while on USB; a plug or unplug now restarts it, and the awake cap counts from there.
- **A sleep that does not happen reboots.** The back-out left the PIR interrupt disabled, the sensor
  rail low (light sensor reads "day") and the SD worker refusing saves until the next reboot.
- **Rescue mode sleeps.** It started no sleep task, so a boot-crash bug on battery ended with an empty
  pack. Now: 30 minutes awake after a wake or command, then deep sleep until the button, a USB plug or
  the 6-hour keepalive; every wake sends the `rescue` report again.
- **One list of crash reset codes** (`rescue_is_crash()`): the sleep code's own list missed the NMI
  watchdog, the code a watchdog bite arrives with on this build.
- **RTSP: `Content-Length: 2147483647` crashed the device.** The length check added two ints, the sum
  wrapped negative and the following `memmove` copied about 2 GB. Any host on the LAN could do it without
  the token. The header is now looked up in the header block only.
- **OTA:** a second `ota` while one is running is refused (it started a second writer on the same
  partition), so is an OTA on battery below 15 % and a URL longer than the buffer. The refusals come back
  on the command channel. A failed download puts the crash count and a forced rescue back (they are
  cleared before the download because the SDK reboots inside it on success), so a wrong URL typed in
  rescue mode no longer ends rescue mode.
- **TCP channel:** a line that fills the 191-byte buffer is answered `too long` instead of being run cut
  off.
- **One reset-name table** (`reset_reason_str()` in night.c): `pwr status` and the boot log now print
  the same names as `sys info` (`power-on`, `deepsleep-rtc`), followed by the code.
- **`tok set` and `wifi set` refuse a value that does not fit** instead of storing it cut off (a 48+
  character token locked the command channel until someone used the UART).
- Simulator: mirrors the above; four new tests (short timed wake, awake cap, token length, rescue
  mode sleeps and survives a failed OTA).

## 0.32.0
- **JPEG quality: the SDK's 50 KB cap is lifted (`cam jpeg UP LOW`).** Every picture the doorbell ever
  served was encoded at IJG quality ~20 (1280x1024) to ~25 (720p): `jpeg_hal_init()` in bk_idk turns on
  the hardware encoder's rate control with `JPEG_BITRATE_MAX_SIZE_1280_720` = 50 KB (floor 30 KB) for any
  1280-wide frame, and the encoder multiplies its ~Q75 base quantisation table (x5 at 1.3 MP) until the
  frame fits, so 42-51 KB per picture whatever the scene. The only knob, `media_app_set_compression_ratio`
  in `JPEG_MODE` (`jpeg_up`/`jpeg_low`), carried the bounds as `uint16_t` (max 63 KB): SDK patch 0013
  widens the struct field, the API and the driver's copy to 32 bits (the HAL registers always were).
  `cam_jpeg_apply()` now sends the bounds after every JPEG open (the SDK re-inits the encoder with its
  defaults at each open; the driver commits them at the next frame-end ISR, so the first frame of an open
  still carries the cap). Default 110/70 KB for the full frame, scaled by the frame height for the 720p
  crop (77/49), KV `db_cam_jpeg`; `cam jpeg 0 0` keeps the SDK default; `cam stat` shows `jpeg UP/LOW KB
  (bytes sent -> result)`. Pictures are about twice the size; CAM_BUF_MAX (150 KB), the 0.31 snapshot
  client buffer (frame + 16 KB) and the SD save buffer (200 KB) all have room. Disabling the control
  instead is not an option: the fixed base table gives ~150-200 KB at 1.3 MP, past the CPU1 frame buffer
  (`CONFIG_JPEG_FRAME_SIZE` 150 KB = the DMA end address).

## 0.31.0
- **A snapshot preempts a live viewer.** `GET /snapshot.jpg` while an RTSP client is playing used
  to get the last JPEG taken before the switch to H.264, or a 503 when there was none (documented
  since 0.22 as "while someone is watching it is the last JPEG"). With go2rtc that is not a corner
  case: HA keeps the RTSP session up for as long as a live view is open and reconnects at every
  wake, so a motion event during (or shortly after) a look at the live picture recorded a stale
  frame; on 2026-11-10 seven of nine motion pictures in the HA gallery were the same picture.
  `cam_want_snapshot()` now closes H.264, opens JPEG for the picture (the usual cold-open settle
  gate applies) and the RTSP client loop takes the camera back (`cam_h264_resume()`,
  `rtsp_cam_acquire` + `rtsp_resync_clients`) once HTTP has been idle for 3 s
  (`CAM_H264_RESUME_MS`, so HA's zone scorer's five snapshots do not ping-pong the encoder). The
  viewer sees a gap of a few seconds and resumes at the next IDR; the RTP clock is kept monotonic
  across the encoder restart. `rtsp_cam_acquire()` (DESCRIBE/PLAY) now also waits for that
  same 3 s of HTTP idle (capped at 5 s) so a viewer reconnecting in the middle of the sequence
  does not take the camera between two snapshots. `/stream` (MJPEG) still yields to a playing
  viewer (503), and `cam mode h264` still pins H.264. `cam stat` shows `resumes N`.

## 0.30.0
- **Full field of view: `cam fov crop|full`** (KV `db_cam_fov`, default crop). `full` reads all 1024 rows
  of the OV9650 (1280x1024, 5:4) instead of the 720-row window: the whole field of view of the lens
  at the same pixel density, so a face is as large as before and the frame simply gains the rows the
  720p crop could only pan over. The frame period is that of the SXGA timing in both modes, so the
  frame rate is unchanged; JPEGs are ~40 % larger (~70 KB), H.264 I-frames too (IMB 120: 77 KB,
  inside the 128 KB CPU1 buffer). The DVP driver validates a non-default size against the sensor's
  capability bits and the SDK has no 1280x1024 bit, so the overlay driver declares 1280x1024 as its
  default size and 1280x720 as the capability; `set_ppi()` writes VSTRT/VSTOP/VREF for either.
  `cam win` only applies to crop. The start-exposure bias of 0.29 applies to crop only (the full
  frame has the sky back in it). No SDK patch.
  The H.264 per-macroblock budgets (`rtsp q`, 120/24) are scaled by 720/1024 in full mode so an
  access unit keeps the 720p byte size: unscaled, 2 of 8 night keyframes passed the 96 KB RTSP cap
  and were dropped. The first IDR after an H.264 open still carries the SDK preset and is dropped
  (`big 1` per open); PLAY forces a new IDR, so nobody sees it. Deployed 2026-11-09 with `cam fov full` (the 720p/304 crop is the same picture
  minus the top 304 rows; both verified at night, a daylight dusk check is still open).

## 0.29.0
- **Vertical window offset: `cam win ROWS`** (KV `db_cam_win`, 0-304, default 0). The OV9650 has 1024
  rows and the stock register table reads the 1280x720 frame from the top of the array (VSTART 6,
  VSTOP 364 in the sensor's 2-row units), so on the wall the picture was mostly sky and a visitor's
  face sat at the bottom edge. The window can now start up to 304 rows lower (the unused rows), which
  pans the view down by up to 42 % of the frame height at the same resolution; the sensor has no
  scaler at 720p, so a wider field of view would need a 640x480 (4:3) mode instead. CPU0 hands the
  offset to the CPU1 sensor driver in `media_camera_device_t.d_info` (unused by the DVP path, copied
  through the mailbox untouched; `d_info.fps` = 0x96 marks it), the driver writes VSTRT/VSTOP/VREF
  right after the init table. Applies at the next open (every wake is one). No SDK patch: the SDK's
  `bk_dvp_camera_get_device()` exposes the struct on CPU1. Mirror/flip (MVFP 0x1e = 0x34 in the
  table) is right for the mounted sensor and stays as it is.
  Side effect handled: the day start-exposure class (`cam_exp_class()`, measured for the sky-heavy
  stock frame) is raised by one class (x4 rows) per 152 rows of offset, because the ground-only frame
  converges a stop or two higher (measured 2026-11-09 at dusk: luma 45 at the settle gate, 87
  converged); `cam exp N` still overrides it. The light-to-class table itself was not re-measured.

## 0.28.1
- **Rescue mode: boot-loop protection for OTA updates** (`src/rescue.c`). The bootloader installs an
  update over the running image and has no rollback, so an image that crashes at every boot needed
  the UART header. Now every crash or watchdog reset (SDK reset reasons watchdog, NMI watchdog,
  faults and asserts; `CONFIG_ASSERT_REBOOT` is on) increments a KV counter, a boot that runs 90 s or
  reaches a normal deep sleep clears it, and after 3 crash resets in a row the firmware starts in
  rescue mode: Wi-Fi, the TCP channel and the OTA client only, one `{"event":"rescue","crashes":N,
  "reset_reason":R,"forced":0|1}` webhook report, and only `rescue ota reboot wifi hook tok`. The camera,
  audio, microSD, PIR, night light, RTSP, policy pull and deep sleep stay off. `ota` clears the count;
  `rescue on|off|crash|status`. Not covered: a crash before the application starts, in the Wi-Fi/OTA
  path, or on CPU1/CPU2 only. The SDK also has an A/B partition scheme with confirm and rollback
  (`CONFIG_HTTP_AB_PARTITION`); switching to it needs a new bootloader and partition table, so one
  UART session, and is left for a day the doorbell is off the wall anyway.
- **microSD: survive a card that loses contact** (the author's is taped in). SDK patch 0011: a failed
  or short block read returned `BK_OK` (the host function computed the error and returned OK, the SD
  layer ignored the result), so FatFs could trust a stale buffer and write it back as FAT or directory
  data; the error now reaches FatFs, which retries and then fails, and the card is dropped. Card detect
  is debounced before a mount (3 reads, 15 ms apart), and the worker unmounts a card that leaves the
  slot while mounted within ~2 s instead of at the next failing write (`removed` in `sd status`).
- **`"sd"` in every webhook report**: `ok`, `nocard` (detect switch open), `fail` (the last mount or
  save failed, none succeeded since) or `off` (automatic saves off); also `health` in `sd status`.
- Board profile: `BOARD_ADC_SUPPLY` (ADC 9, the supply sense reported as `mv`) replaces two literal 9s.
- Simulator: `sd` field, `sim card in|out`, the `rescue` command and rescue mode (`test_rescue.py`).
- Correction to 0.28.0's note on GPIO 6 in deep sleep: driving the card-detect line low is the
  low-power choice. The stock firmware's internal pull-up suggests no external one, so with the card
  out nothing flows, and with the card in the switch grounds the pin anyway (an input with the
  internal pull-up would draw through it all night).

## 0.28.0
Restructuring release (2026-10-17): no feature changes; the project is now **freebell-bk7258**
(boot banner, heartbeat and `FW_NAME`).
- **Board profile.** Every GPIO, ADC channel and the battery divider ratio live in
  `src/boards/ip108_main_v05.h`, selected by `src/board.h`; modules no longer hard-code pin numbers.
  A new board is a new profile (`-DDOORBELL_BOARD_HEADER='"boards/<board>.h"'`); `board.h` fails the
  build when a profile misses a name. Verified as a no-op by comparing clean builds function by
  function: the only differences were the `__LINE__` values the SDK's `os_malloc()` macro embeds.
- **`app_main.c` (3181 lines) split into modules:** `cmd.c` (reply buffer, TCP channel, dispatcher,
  token, reboot, command table), `net.c` (Wi-Fi, webhook reports, button/PIR events, reporter,
  wifi/hook/ota), `camera.c` + `cam_http.c`, `audio_engine.c`, `ringfx.c` (light sensor, ring
  effects, ring/led), `board_io.c` (GPIO/ADC/KV helpers, `pin`/`adc`), `bringup.c`; `app_main.c`
  keeps startup (module init calls in the original order) and the power hooks, which now go
  through small module APIs (`audio_busy()`, `net_reports_pending()`, `camera_close_for_sleep()`,
  ...). `app_internal.h` is what the modules share. Code moved verbatim.
- **Bring-up tools behind `DOORBELL_BRINGUP`** (`src/features.h`, default 0): `mem` and
  `cam probe` (rails, I2C scans, power scan, bit-banged I2C) are only in bring-up builds; `pin` and
  `adc` stay. OTA package 4.3 KB smaller.
- **One build flavour.** The camera-less bk_idk-only build is gone; sources moved
  `project/main/` -> `src/`, the bk_avdk project `project-avdk/` -> `project/`,
  `scripts/build-avdk.sh` -> `scripts/build.sh` (`BUILD=build-avdk.sh` still accepted by
  `release.sh`). `FW_VERSION` / `FW_NAME` in `src/version.h`.
- `scripts/flash.sh` flashed the stale camera-less `doorbell-fw_latest.bin` by default; it now
  flashes `doorbell-fw_latest_all-app.bin`, refreshed by every build.
- `tools/smoke.py`: read-only on-device snapshot (status commands, every pin config word,
  snapshot, `/`, `/cmd`, RTSP handshake) and a diff that separates moved numbers from real
  changes; used to verify this release on the device.
- Simulator: CI was red since 0.25.0 because the virtual doorbell could not re-open its ports
  after a simulated reboot or sleep on Linux (`server_bind()` override skipped `SO_REUSEADDR`,
  listeners closed without `shutdown()`); fixed.
- Known, not changed here: before deep sleep the firmware drives GPIO 6 (microSD card detect, an
  input) low with the camera rails (see 0.28.1: this is the low-power choice).

## 0.27.0
- **Daylight snapshots after a cold open are no longer white** (2026-10-05). Every camera open
  now reads the light sensor and passes a scene hint (`day`/`night`) to the CPU1 sensor driver in
  the spare high bits of `media_camera_device_t.info.fps` (a bit-mask enum; CPU1 copies the struct
  through the mailbox unchanged and calls `set_fps()` with it right after the init table, no SDK
  patch; the enum is one byte, so bit 7 = night, bit 6 = day, five bits = a start-exposure
  class). Day: AEC/AGC off, COM11 night mode off, AGC ceiling 2x, AE target 0x78/0x68, a start
  exposure from the light reading (1 row on a sunny day; `cam exp N` to fix one, KV `db_cam_exp`)
  and unity gain, and the AEC/AGC take over **one second later** from a CPU1 thread: enabled on a
  correctly exposed stream the engine stays put, while any AEC-on start overshoots to ~130 rows on
  the dark start-up frames and needs ~4 s to come back (writing the registers with AEC enabled did
  nothing at all, measured); night: the shipped table plus the stock firmware's
  black-and-white registers (`0x3a=0x11`, `0x67/0x68=0x80`). `cam scene auto|day|night|stock`
  (KV `db_cam_scene`) overrides the reading; `stock` restores the 0.26 behaviour. CPU1 leaves a
  register read-back and a 15 s AEC trace in two globals readable with `mem` (addresses in
  `docs/notes/camera.md`).
- Fixed on the way: the wake report's `light_read_mv()` could drop GPIO 28 under an open in
  progress (a cold wake read 31 mV and would have picked `day` at night); `/snapshot.jpg` clients
  allocate the current frame size instead of 150 KB each, and answer `503 busy (mem)` instead of
  closing the socket when PSRAM is short (HA's wake photo + preview + a third client). The IR-cut coil is pulsed (GPIO 54 day / 55 night, 300 ms, overlapping the open's own
  delays) when the scene differs from the last pulse (KV `db_ircut`); `cam ircut day|night` by hand.
- **Exposure settle gate**: `/snapshot.jpg`, the first MJPEG frame and the SD save wait after an
  open until `cam settle N` frames arrived (default 16) or, after N/2 frames, three consecutive
  JPEGs are within `PCT` % in size (4), capped at `MS` after the open (4500; KV `db_cam_settle`
  "N MS PCT"). The
  wait is reported in the `X-Settle-Ms` response header and in `cam stat` (`scene`, `open_frames`,
  `settled <how>@<ms>`, `wait`, `settle`, `ircut` fields). Measurements before/after in
  `docs/notes/camera.md`.
- tools: **remote builder** (2026-10-04). `scripts/build-remote.sh` mirrors the working tree to an
  x86-64 host over ssh/rsync, runs `scripts/build-avdk.sh` (or `build.sh` with `--bare`) there and
  copies the images back into `FW_DIR`; flags `--no-sync-back`, `--shell`; keys `REMOTE_BUILD_HOST`,
  `REMOTE_BUILD_PORT`, `REMOTE_REPO_DIR`, `REMOTE_SDK`, `REMOTE_AVDK`, `REMOTE_OUT`,
  `REMOTE_FW_DIR`, `REMOTE_WAKE` in `scripts/env.example`; `release.sh` accepts
  `BUILD=build-remote.sh`. `build.sh`/`build-avdk.sh` now run under docker as well as podman
  (`CONTAINER_RUNTIME` to force one; the podman-machine start only runs where a machine exists),
  `build.sh` takes `GIT_REV` for the image name and uses a portable `stat`. The author's remote is a
  WSL2 Ubuntu-24.04 on a Windows 11 desktop (`docs/notes/remote-build.md`): full build 41 s,
  incremental 15 s, against ~11 min / ~100 s emulated on the laptop.

## 0.26.2
- **Radio chimes no longer ring at every boot/wake** (2026-10-04, SDK patch
  `0010-gpio-default-map-doorbell.patch`). The SDK's boot-time pin map (`GPIO_DEFAULT_DEV_CONFIG`,
  written by `bk_gpio_driver_init()` at every reset, before our code) had GPIO 53 = the doorbell
  button = the 433 MHz chime transmitter's key line as an LCD_B2 peripheral output; the idle
  peripheral held it low until `inputs_init()` reclaimed it, which is a button press to the
  transmitter. The patched table follows the stock firmware's (disassembled): 53 input + pull-up,
  6/7 hi-Z, 27-39 peripheral functions off until the camera driver maps them, 25/26/50 keep their
  level through low power. CPU1/CPU2 apply no table (SDK defconfig), like the stock. Story in
  `docs/notes/pin-mapping.md`, row-by-row in `docs/notes/sdk-patches.md`.
- `pwr hold9` default **off** (0.26.1 shipped it on): the rail theory it tested is superseded; a
  stored `db_pwr_hold9=1` still applies until `pwr hold9 off`.
- GPIO 51 (the stock firmware's second key, not wired here) parked as input + pull-up at boot.
- Simulator: `pwr hold9 on|off`.

## 0.26.1
- `pwr hold9 on|off` (KV `db_pwr_hold9`, default on in this version): keep the GPIO 9 sensor rail
  high through deep sleep (`bk_gpio_register_lowpower_keep_status`) instead of dropping it in
  `app_power_prepare_sleep()`. First attempt at the chimes ringing at every wake, on the theory that
  the rail's power cycle keyed the 433 MHz transmitter; it did not stop them (the cause was the boot
  pin map, see 0.26.2).

## 0.26.0
- **Full-duplex two-way audio over RTSP with echo cancellation** (2026-10-04, feature "duplex"). New
  `project/main/audio_voc.c`: the SDK's `aud_intf` voice mode (ADC/DAC, AEC, noise suppression and
  G.711 on CPU1, API on CPU0 over the media mailbox) as a second audio engine, 8 kHz G.711 A-law in
  20 ms frames. The RTSP stream now has three tracks: `track0` H.264, `track1` PCMA/8000 microphone
  (`a=recvonly`), and, when the client asks with `Require: www.onvif.org/ver20/backchannel` (go2rtc
  does), `track2` PCMA/8000 `a=sendonly` = the ONVIF backchannel into the speaker. Each track has its
  own transport (TCP interleaved or UDP), aggregate PLAY/PAUSE. The engine starts with the first
  audio track set up (retried every 0.5 s while the chime holds the hardware) and stops with the last
  client. The SDK's PA control is off for CPU1 (`CONFIG_AUD_TRAS_DAC_PA_CTRL=n`: it would drive
  GPIO 5, a camera rail); CPU0 switches the real amplifier pin around start/stop.
- **One engine at a time, nothing lost**: while the voc engine runs, `/speak`, `spk tone|play|net`
  and the ring chime play through its speaker tap (PCM -> A-law, paced to real time; the far end is
  muted for that moment) and `/mic.wav` reads its microphone tap (an **8 kHz** WAV while a session
  is live, 16 kHz otherwise). The half-duplex "mute the mic while the speaker plays" rule only
  applies to the raw engine; with the AEC on, both directions run at once.
- Commands: `talk aec on|off` (KV `db_talk_aec`, default on, switches live), `talk vocmic N` (KV
  `db_voc_mic`, ADC gain for the voice engine, default 0x3f), `talk voc on|off` (start the engine by
  hand for bench tests), `talk status` shows `engine raw|voc` plus a `[voc]` line with frame counters;
  `rtsp status` gained an audio line (engine, clients, mic/backchannel counters) and per-track client
  state (`v:tcp a:tcp b:tcp`).
- Sleep: a connected RTSP client and a running voice engine count as busy.
- Measured: echo of a -12 dBFS 1 kHz tone in the mic track -10 dBFS with the AEC off, below the floor
  (-100 dBFS, broadband -37..-55 dBFS) with it on; first mic packet 225 ms after PLAY; go2rtc (HA
  2026.9.4) lists the producer as `video recvonly H264`, `audio recvonly PCMA/8000`, `audio sendonly
  PCMA/8000`. Heap at boot 87 KB (0.25.0: 97 KB; 10 KB of new rings/buffers).
- `tools/rtsp_backchannel.py`: stdlib RTSP client that does what go2rtc does (DESCRIBE with the
  Require header, SETUP mic + backchannel interleaved, PLAY, 20 ms G.711 frames from a tone or a WAV)
  and records the mic track with a Goertzel/rms analysis, for the echo-attenuation measurement.
- Simulator: the new `talk` subcommands and reply lines; the ffmpeg RTSP stand-in advertises a
  PCMA/8000 track (note: `ffmpeg -rtsp_flags listen` is broken in FFmpeg 8.0 on macOS; the stand-in
  needs an older ffmpeg).
- Home Assistant: `docs/homeassistant/` two-way audio notes (go2rtc view, the HA frontend is still
  listen-only) and an `Answer` action on the ring push.

## 0.25.0
- **Smart RTC schedule** (2026-10-04, `power.c`): `pwr sched DAY_START DAY_END DAY_MIN NIGHT_MIN`
  (KV `db_pwr_sched`, default `07:00 22:00 15 60`, on by default) picks the RTC wake interval from
  the local time (SNTP clock + `sd tz`, `app_time_local()` in sdcard.c) or, while the clock is
  unsynced, from the light sensor (dark = night, the `ring dark` threshold). Battery derating:
  < 30 % doubles the interval, < 15 % forces 180 min and the PIR wake off (`pwr status` shows
  `(FORCED OFF: battery)`). `pwr sched off` = the fixed `snap_min` of before. `pwr status` and
  `pwr sched` show the computed next interval and why; every report carries `sleep_min` and the
  effective `wake_pir`.
- **Policy pull** (`policy.c`): `pwr policy URL|auto|off|pull` (KV `db_pwr_policy`, default auto =
  `http://<hook host>:<hook port>/local/doorbell/policy.json`). Once per boot, right after the IP and
  before the boot report, the device GETs the file (3 s timeout, <= 1 KB) and applies the
  whitelisted keys `day_start day_end day_min night_min wake_pir pir_sens dark_mv volume night_auto
  keep_s sd_auto` through the same commands as the shell (persisting in KV), only where the value
  differs. Never sleep on/off, hook or token. One summary line in the log; the boot report carries
  `"policy":"applied|none|error"` and `"policy_rev"` (the file's `rev`). `pwr sched off` on the
  device wins over the schedule keys.
- `vol 0-100` (KV `db_vol`, default 100 = the clean maximum 0x1c): linear DAC gain for the chime
  and for talk with `gain auto`; `spk cfg gain N` is a raw override, `spk cfg gain auto` releases it.
- `GET /cmd?t=TOKEN&c=COMMAND` on :8080 runs the shared dispatcher (`app_exec()`, now also behind
  the TCP channel, serialised by a mutex) and returns the reply as text/plain; 403 without the right
  token or with no token set. `GET /log?t=TOKEN` streams the RAM log.
- RAM log: the firmware's own `os_printf` lines (every project/main file, via `applog.h`) go to an
  8 KB ring; `log [N<=600]`, `log stat`. The SDK's async log path has no output hook, so SDK-internal
  lines are UART-only. The TCP channel logs the peer address with every command (`[tcp] 192.168.2.66:
  sys info`): every command restarts the idle timer, so an unexpected poller keeps the device awake.
- Battery read reused for 2 s (`batt_adc_mv()`): a second ADC burst right after the first reads the
  cell ~160 mV low (the divider cannot recharge the sample capacitor), which made the schedule derate to
  "2 %" in the first 0.25.0 build. `db_reply()` buffer 300 -> 640 (the longer `pwr status` was cut).
- USB wake: GPIO 19 is configured as input with pull-down (and kept so through the sleep) before
  deep sleep, pull-disable again at boot. Unverified until a charger is at hand.
- Home Assistant: seven input helpers, `doorbell_policy.py` + `shell_command.doorbell_policy_write`
  (helpers -> policy.json with `rev` = timestamp), automation `doorbell_bk7258_policy`,
  `rest_command.doorbell_cmd` (URL with the token from `secrets.yaml`), `sensor.doorbell_bk7258_policy`,
  policy fields in the webhook fan-out and the boot logbook line, setting tiles on the dashboard.
- Simulator: `vol`, `log`, `pwr sched`, `pwr policy` (a real GET + apply), `/cmd`, `/log`, the new
  report fields; tests for `/cmd` auth, the volume mapping, the schedule and a policy pull.

## 0.24.4
- **microSD: the ring that wakes the device from deep sleep is saved** (2026-10-04). First real wake on
  0.24.3: the ring job ran at ~0.5 s uptime, before the media pipeline existed, the mount failed
  (`fail 1`) and the old "skip the card for 60 s after a failed mount" rule then dropped the next
  events (`drop 2`). Now automatic saves are deferred until uptime 3 s, a mount/frame failure is
  retried 3 times with 2/4/8 s backoff (jobs keep the event's tick: file name = event time, `up<N>`
  before SNTP), a fresh event during a pending retry joins it, and the 60 s skip only follows an
  exhausted chain. The same event twice within 2 s saves once. Every drop has a reason in `sd status`
  (`drop N (ring: duplicate +812 ms)`), plus `defer`/`retry`/`pending` counters.
- TCP command reply buffer 320 -> 640 bytes: `sd status` (3 lines) was cut off after line 2, the
  `bringup:` trace never reached `dbcmd.py`.

## 0.24.3
- **microSD power corrected** (2026-10-04): the slot is on the **camera supply (GPIO 28)**, GPIO 13 is the
  battery ADC only (0.24.2's "GPIO 13 powers the card" came from the stock SDK glue and HA snapshots
  keeping the camera open). The SDK's `bk_sd_card_init` also only completes with the media pipeline up
  (CPU at full clock, VIDP on): with the camera closed every 100 kHz probe command works but the init
  times out. A mount now opens the JPEG camera first (`app_sd_cam_ready()`) and votes
  `PM_DEV_ID_SDIO` -> 320 MHz. `sd pwr` default **none** (a stored 6 or 13 is migrated).
- On-demand mount: nothing is mounted while idle; ring/motion/`sd save` mount, save and keep the card for
  `sd keep S` (`db_sd_keep`, default 30 s, min 5) after the last save, then unmount, deinit and release
  the vote. `sd mount` pins the card ("manual") until `sd umount`; `sd umount keep` leaves a power pin
  high. Boot auto-mount and the 10-minute re-detect are gone; a failed on-demand mount makes automatic
  events skip the card for 60 s. `sd_prepare_sleep()` is called from `app_power_prepare_sleep()`.
- Pre-condition before the SDK init (`sd_precondition`: fresh host at 100 kHz, CMD0 x2, CMD8): a silent
  card fails in ~1 s instead of the SDK's 128 blind CMD8 retries. `sd pre FLAGS [GAP_MS]` (`db_sd_pre`)
  tunes it (1 CMD55, 2 CMD1, 4 skip, 8 power cycle first, 16 no camera, 32 no vote). SDK patch **0009**:
  `SDIO_CMD_WAIT_TIME` 4 -> 30 ms so the response wait outlasts the 25 ms hardware timeout.
- `sd status`: card in/out (cd), cam, vote, pin, mounted/manual/keep left, last-mount capacity/free/
  time and counts, cold save time, saved/fail/drop, last file, `bringup:` trace of the last mount.
- power.c: with a power pin on GPIO 13 the battery read is cached (`(cached: sd power)`) while the pin
  is driven and 10 s after; not active with the default `none`.

## 0.24.2
- microSD bring-up (2026-10-04): **GPIO 13 is the card power enable** (what the stock SDK glue drove via
  `bk_gpio_ctrl_external_ldo`), **GPIO 6 is card detect** (input, pull-up, 0 = inserted), not power.
  `sd pwr` default is now `none` (a stored 6 is migrated); `sd pwr 13` drives the pin exactly like the
  SDK helper and holds it while the card is in use; GPIO 6 removed from the camera rails; `sd status`
  shows `cd=0|1`. The battery ADC15 read (same pin) returns the last value while GPIO 13 is held.
- `sd_pins_apply()` reproduces the SDK default SDIO rows (`GPIO_IO_DISABLE` + pull-up, then
  `gpio_sdio_one_line_sel(mode 0)`, capacity 3); config word `0x378` verified.
- `sd probe [cmd|pins|lines|regs]`: FatFs-free diagnostics (pin config words and function select,
  bus lines floating/held, SDIO host registers, CMD0/CMD0/CMD8/CMD55/CMD1 with return codes).
- `pin get/in/out/hiz/raw` and `pin dump N` reply over TCP; new `pin cfg N` decodes one pin's AON word
  and system function-select nibble.
- `sd_do_save` frees its 200 KB PSRAM frame buffer after each save: holding it starved the :8080 HTTP
  server's own buffer and every request got an empty reply after the first card write.
- `sd pins` (GPIO 14/15/16 group) removed: it double-mapped the SDIO functions and GPIO 15 is the
  charging input. Mount: skipped when `cd=1`, 500 ms power settle, SDIO host driver deinit/init before
  `bk_sd_card_init`, one retry after a power cycle. `sd probe lines` refuses while the card is in use.
- First successful card mount and writes on the device (32 GB card B, FAT as shipped). Open: the
  auto-mount right after a reboot still fails until an `sd probe` has run (docs/notes/sdcard.md).

## 0.24.0
- Optional microSD storage (`sdcard.c`): SDIO host + FatFs, a JPEG per ring/motion under
  `/doorbell/`, SNTP time with `sd tz`, `sd` command family; SDK patch 0008 (real FAT timestamps).
- Virtual device (`sim/virtual_doorbell.py`), pytest suite and GitHub Actions workflow;
  `tools/dbcmd.py --host/--port/--token`.
- Merge fix: single `app_reply`, `app_cam_grab` via `cam_want_jpeg`. No-card path, NTP and tz
  verified on the device.

## 0.23.1
- `/mic.wav` sends the first 200 ms as silence (ADC start transient measured at ~60 ms full scale +
  ~110 ms DC settle).

## 0.23.0
- Two-way audio over HTTP (`talk.c`): `POST /speak` (raw or WAV, resampled on the device),
  `/speak?tone=`, `/speak?url=`, `/mic.wav` live or fixed length, `/talk` page; `talk` command.
- Home Assistant talk scripts (`script.doorbell_say` via TTS, `script.doorbell_play`).

## 0.22.3
- Power the camera off when `media_app_camera_open` fails so the acquire retry is a real power
  cycle.

## 0.22.2
- Camera power-off 800 ms + 150 ms settle before the PWDN/RESET pulse (250/60 left 3 of 8 cold
  opens silent); stall self-heal (open 4 s without a frame -> power cycle); acquire retries a silent
  open once.

## 0.22.1
- Cut the camera rails (GPIO 28/5/6) on every close so a reopen is a sensor power-on reset: fixes
  the close/reopen wedge hit by the JPEG <-> H.264 switch. `mem HEXADDR [N]` peek command. HA
  helper nests `rtsp_transport` under `advanced`.

## 0.22.0
- H.264 live stream over RTSP (`rtsp.c`): own RTSP/1.0 server, RFC 6184, TCP interleaved + UDP,
  up to 3 clients; camera encoder mode policy `cam mode auto|jpeg|h264`; CPU1 GOP/SEI/buffer config.

## 0.21.1
- Hold the PIR sensitivity bits (GPIO 25/26) through deep sleep when `wake_pir` is on.

## 0.21.0
- Battery, charger and deep sleep (`power.c`): battery on ADC15 x2, USB/charging on GPIO 19/15,
  pm v2 deep sleep with button/USB/UART/PIR/RTC wake, `pwr` command; `batt_mv batt_pct usb
  charging` in every report and the `wake` event with `reason`. HA template sensors + low-battery
  automation.

## 0.20.2
- GPIO interrupts on CPU0 only (SDK patch 0007): CPU1 used to clear CPU0's PIR/button edges while
  the camera was open. PIR level poller as a safety net; `pir status` shows the driven GPIO 50.

## 0.20.0
- PIR control (`pir.c`): GPIO 50 enable, GPIO 25/26 sensitivity, KV cooldown, `pir` and `motion
  test` commands; ring/motion snapshot pushes in the HA webhook automation.

## 0.19.0
- Night light arbiter on the white LED (camera + dark, motion, press), blue ring Wi-Fi indicator,
  amplifier pop fix (DAC starts on zeros before the PA), `night` and `sys info` commands, HTTP `/`
  is a status page.

## 0.18.x
- Ring effects on a press (bell chime, blue ring blinks, white light when dark; `ring test|dark|fx`).
- 0.18.5: light sensor on ADC14 powered via GPIO 28, dark = above threshold, `light_mv` in reports.

## 0.17.x
- 0.17.0: HTTP camera server on 8080 (`/snapshot.jpg`, MJPEG `/stream`, opens the camera on
  demand); `tools/ha_generic_camera.py` for the HA generic-camera config flow.
- 0.17.1: 6 HTTP clients (HA holds the MJPEG stream), stalled clients dropped.

## 0.15 - 0.16.1
- Camera works: AVDK build flavour (`project-avdk/`, `scripts/build-avdk.sh`), OV9650 driver port
  with the sensor configuration the shipped firmware uses, `cam` command; pin map from the shipped
  firmware (camera power/reset, IR-cut, PIR, battery, SD).

## 0.14.x
- `led` command for the white fill LED (GPIO 44); 0.14.1: GPIO 45 is the blue button ring, not IR.

## 0.13
- Audio DMA engine for DAC and ADC, rate/clock options, clean default gain (0x1c), analysis tools.

## 0.10 - 0.12
- Speaker amplifier enable found (GPIO 46), mic tone metering, raw TCP audio streaming
  (`spk net`, `mic rec`).

## 0.9.x
- TCP command channel on 2323 with a shared token (`tok set`); OTA images served from Home
  Assistant; `scripts/release.sh` for cable-free releases (SDK patch 0004 for HA's empty `Server:`
  header).

## 0.8.x
- `ota URL` command (SDK HTTP OTA client into the `ota` partition); ring reports rate-limited to
  one per 10 s; button confirmed on GPIO 53.

## 0.7.0
- Wi-Fi station with credentials in KV (`wifi set`), JSON reports to a Home Assistant webhook on
  boot/ring/motion/heartbeat (`hook`), pin-mapping tools.

## Before 0.7
- 0.2.0: `reboot` command restores the boot GPIO config so the ROM download window is reachable
  (`flash.sh --kick`). 0.4.0: `pin` commands reclaim pins from peripheral functions. 0.1: SDK sample
  app builds, flashes and boots past the PSRAM hang (SDK patch 0001); flash read/write tools and a
  verified backup of the shipped firmware.
