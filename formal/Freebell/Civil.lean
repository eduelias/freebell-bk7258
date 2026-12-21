import Freebell.Util
/-!
# Epoch to date (`src/wallclock.c`, `wc_civil`; SD file names, FAT time stamps, the power schedule)

Howard Hinnant's `civil_from_days` as the C code computes it on `uint32_t`. For every day a
`uint32_t` second count can reach (`2^32 / 86400 < 49711`) no intermediate exceeds 2^32, so `Nat`
is exact. Checked against a slow reference that counts years and months one by one.
-/

namespace Freebell.Civil

def civilFromDays (days : Nat) : Nat × Nat × Nat :=
  let z := days + 719468
  let era := z / 146097
  let doe := z - era * 146097
  let yoe := (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365
  let yy := yoe + era * 400
  let doy := doe - (365 * yoe + yoe / 4 - yoe / 100)
  let mp := (5 * doy + 2) / 153
  let d := doy - (153 * mp + 2) / 5 + 1
  let m := if mp < 10 then mp + 3 else mp - 9
  (yy + (if m ≤ 2 then 1 else 0), m, d)

def leap (y : Nat) : Bool := y % 4 == 0 && (y % 100 != 0 || y % 400 == 0)

def mdays (y m : Nat) : Nat :=
  match m with
  | 2 => if leap y then 29 else 28
  | 4 | 6 | 9 | 11 => 30
  | _ => 31

def daysFromCivil (y m d : Nat) : Nat :=
  (List.range (y - 1970)).foldl (fun a i => a + (if leap (1970 + i) then 366 else 365)) 0
    + (List.range (m - 1)).foldl (fun a i => a + mdays y (i + 1)) 0 + (d - 1)

/-- valid month and day, and the reference maps the date back to the same day, for all of uint32 -/
theorem roundtrip :
    allBelow (fun days =>
      let (y, m, d) := civilFromDays days
      1 ≤ m && m ≤ 12 && 1 ≤ d && d ≤ mdays y m && daysFromCivil y m d == days) 49711 = true := by
  native_decide

/-- the last uint32 second is in 2106: inside the 7-bit FAT year field (1980..2107) -/
example : (civilFromDays 49710).1 = 2106 := by native_decide

/-- intermediates stay below 2^32 for every reachable day (so the C `uint32_t` code cannot wrap) -/
theorem no_overflow : allBelow (fun days =>
    let z := days + 719468
    z < 2 ^ 32 && 5 * (z % 146097) + 2 < 2 ^ 32) 49711 = true := by
  native_decide

end Freebell.Civil
