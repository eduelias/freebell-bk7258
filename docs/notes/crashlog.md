# Reading a crash over the air (0.33.1)

The SDK reboots with a crash-type reset code (0x7 to 0x17) after a failed `BK_ASSERT`, an illegal
instruction or a data abort, and prints where only on the UART. This build has no UART attached in
daily life, so the application keeps the crash itself.

## What is recorded, and where

`bk_crash_record()` (a weak hook the SDK calls, patch 0014; the strong one is `src/crashlog.c`) runs
with interrupts off, at the moment of the crash, and writes one 1.5 KB record with the SDK's own flash
calls into one of two sectors: 0x3FA000 or 0x3FB000 (the last two sectors of the writable `usr_config` partition, 0x3EB000 to 0x3FC000: blank in the stock
dump, used by nothing here, untouched by OTA; the SDK flash driver refuses writes outside its
partition table, so free space beyond it would not work). Slots alternate, the newer sequence
number wins, and a CRC covers the record, so a write cut short by the watchdog leaves the previous
record intact.

| Field | Meaning |
|---|---|
| `reason` | SDK reset code (0xe assert, 0x7 illegal jump, 0x8 illegal instruction, 0x9 misaligned, 0xa data abort, ...) |
| `pc` | where it happened: the faulting instruction for a fault; for a `BK_ASSERT` the return address of `bk_reboot_ex()`, i.e. the asserting function |
| `ra`, `sp` | return address and stack pointer at the time |
| `stack` | 64 words from `sp` upward; return addresses show up among them |
| `task`, `heap`, `tick` | running task, free heap, milliseconds since boot |
| `log` | the last 1.2 KB of the RAM log before the crash |

Not recorded: a watchdog bite (no code runs), a brownout, a crash on the camera CPU (CPU1).

## Reading it

- Home Assistant: after the boot report the device sends `{"event":"crash", "c_pc", "c_ra", "c_reason",
  "c_task", "c_seq", "c_fw", "c_up_s"}` once (a record is marked sent only after a 2xx answer).
- On the LAN: `python3 tools/dbcmd.py crash` (summary) and `python3 tools/crashdecode.py --live`
  (`crash dump`, `GET /log`, then symbols from `$FW_DIR/doorbell-fw_<fw>_app.map.gz`, kept by `scripts/build.sh`).
- From the event only: `python3 tools/crashdecode.py --pc 0206e744 --ra 0206e748 --nm app.map.gz`.

The device sleeps most of the time: a command needs an awake window (30 s after a timed wake, 2 minutes
after a press, motion or boot). A crash boot stays awake 2 minutes, so the record can be read right
after a crash.

## Verified on the device (2026-11-24)

`crash assert` gave reset 0xe with `pc` in `assert_task` and `bk_reboot_ex` on the stack; `rescue crash` (null call)
gave reset 0x12 (MPU fault), `ra` in `crash_task`. Both were read back over Wi-Fi and decoded without a cable.
The flash driver only writes inside its partition table (`bk_flash_partition_write_perm_check_by_addr`), so
the first version, which used free flash beyond the partitions, failed with -1 on both calls.

## Testing

`crash assert` triggers a real `BK_ASSERT` in a task (the SDK macro, then the reboot path);
`rescue crash` calls a null pointer (the trap path). Both count as crash resets for the rescue
mode (three in a row). `crash clear` erases both sectors.
