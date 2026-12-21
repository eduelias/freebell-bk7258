import Freebell.Util
/-!
# Battery percentage (`src/power.c`, `batt_pct`)

The table is a copy of the C one; `sim/tests/test_contract.py` fails when the two differ.
Integer division as in C (`uint32_t`, all operands non-negative, so `Nat` is exact).
-/

namespace Freebell.BattPct

def tbl : List (Nat × Nat) :=
  [(4150, 100), (4080, 95), (4000, 88), (3920, 78), (3850, 66), (3790, 55), (3740, 45),
   (3700, 35), (3660, 25), (3620, 15), (3570, 8), (3500, 3), (3400, 0)]

def interp (mv : Nat) : List (Nat × Nat) → Nat
  | (hi, hp) :: (lo, lp) :: rest =>
    if mv ≥ lo then lp + (hp - lp) * (mv - lo) / (hi - lo) else interp mv ((lo, lp) :: rest)
  | _ => 0

def battPct (mv : Nat) (chg : Bool) : Nat :=
  let mv := if chg then (if mv > 80 then mv - 80 else 0) else mv
  if mv ≥ 4150 then 100 else interp mv tbl

/-- the ADC reads at most 3300 mV x the divider (`pwr ratio`, 200 % by default): 6600 covers it -/
def MAX := 6600

theorem bounded : allBelow (fun mv => battPct mv false ≤ 100 && battPct mv true ≤ 100) MAX = true := by
  native_decide

theorem monotone : allBelow (fun mv => battPct mv false ≤ battPct (mv + 1) false) MAX = true := by
  native_decide

/-- no visible cliff: at most 1 % per mV -/
theorem smooth : allBelow (fun mv => battPct (mv + 1) false ≤ battPct mv false + 1) MAX = true := by
  native_decide

/-- the charging correction only ever lowers the reading -/
theorem charging_lower : allBelow (fun mv => battPct mv true ≤ battPct mv false) MAX = true := by
  native_decide

end Freebell.BattPct
