import Std.Tactic.BVDecide
/-!
# Ring report rate limit (`src/net.c`, `button_isr`)

`if (now - s_last_ring_report_ms > 10000)` on `uint32_t` milliseconds since boot (`BitVec 32`).
-/

namespace Freebell.RingRate

abbrev T := BitVec 32
def reported (now last : T) : Bool := (10000 : T).ult (now - last)

/-- before 0.32.1 the limiter started at 0: a press 8 s after boot sent no webhook -/
example : reported 8000 0 = false := by decide

/-- 0.32.1 starts it at `0 - 10001`: every press in the first 10 s of uptime is reported -/
theorem first_press_reported : ∀ now : T, now.ule 10000 = true → reported now (0 - 10001) = true := by
  unfold reported
  bv_decide

/-- The `now - last` idiom is wrap-safe: across the 49.7-day tick wrap it still measures the real
elapsed time `d`, as long as `d < 2^31`. -/
theorem elapsed_wrap_safe : ∀ last d : T, d.ult 0x80000000 = true → (last + d) - last = d := by
  bv_decide

/-- Two presses closer than 10 s never both report (the limiter's job), wherever the clock is. -/
theorem at_most_one_per_10s : ∀ last d : T, d.ule 10000 = true → reported (last + d) last = false := by
  unfold reported
  bv_decide

end Freebell.RingRate
