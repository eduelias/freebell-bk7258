# Proofs (`formal/`)

Lean 4 models of the firmware's pure logic, and machine-checked properties of them. They cover what
the simulator cannot: the simulator re-implements the firmware in Python, so a bug in the C (for
example a C `int` overflow) passes its tests.

```bash
cd formal && lake build      # toolchain from lean-toolchain (elan installs it); ~20 s, no Mathlib
```

| File | C code | Checked |
|---|---|---|
| `RtspLength.lean` | `process_rx` length check, `src/rtsp.c` | the pre-0.33.0 check let `Content-Length: 2147483647` through (negative total, hard fault); the current one is sound and complete for every 32-bit input (`bv_decide`) |
| `RingRate.lean` | ring report rate limit, `src/net.c` | the first press after boot is reported; `now - last` is wrap-safe; at most one report per 10 s |
| `Rescue.lean` | KV flags, `src/rescue.c` | `rescue on` + `rescue off` no longer leaves rescue forced; after a clear the next boot is normal; a failed OTA puts the flash back as it was; three crash resets enter rescue mode |
| `BattPct.lean` | `batt_pct`, `src/power.c` | 0-100, monotone, at most 1 % per mV, charging only lowers it, for every mV up to 6600 |
| `Civil.lean` | `wc_civil`, `src/wallclock.c` (also tested as C on the host: `sim/tests/test_wallclock.py`) | valid dates and a round trip against a slow reference for every day a `uint32_t` epoch reaches; no `uint32_t` wrap |

Limits:

- The models are copied by hand. `sim/tests/test_contract.py` fails when the C lines they copy
  change (the battery table and the key expressions); update the model with the C.
- `BattPct` and `Civil` check every input by evaluation (`native_decide`), which trusts the Lean
  compiler as well as the kernel.
- Nothing here covers the SDK, the hardware, tasks or the network stack.
