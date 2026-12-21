/-!
# Rescue-mode flags (`src/rescue.c`)

KV state that survives a reset: `db_crashes` and `db_rescue`. RAM state of the running boot:
`s_forced` (loaded from `db_rescue` at boot) and `s_active`.
-/

namespace Freebell.Rescue

def RESCUE_AFTER := 3

structure Kv where
  crashes : Nat
  rescue : Nat
deriving DecidableEq, Repr

structure Boot where
  kv : Kv
  forced : Bool
  active : Bool
deriving DecidableEq, Repr

/-- `rescue_boot_check()` -/
def boot (kv : Kv) (crash : Bool) : Boot :=
  let kv := if crash then { kv with crashes := kv.crashes + 1 } else kv
  let forced := kv.rescue == 1
  { kv, forced, active := forced || decide (kv.crashes ≥ RESCUE_AFTER) }

/-- `rescue on`: KV only -/
def on (b : Boot) : Boot := { b with kv := { b.kv with rescue := 1 } }

/-- `rescue_clear()` before 0.33.3 -/
def clearOld (b : Boot) : Boot :=
  let b := { b with kv := { b.kv with crashes := 0 } }
  if b.forced then { b with forced := false, kv := { b.kv with rescue := 0 } } else b

/-- what `rescue_clear()` remembers for `rescue_unclear()` (0.33): crashes, this boot forced, the KV flag -/
structure Saved where
  crashes : Nat
  forced : Bool
  kv : Bool
deriving DecidableEq, Repr

/-- `rescue_clear()` since 0.33.3 (`rescue off`, and before every OTA download) -/
def clear (b : Boot) : Boot × Saved :=
  ({ b with forced := false, kv := { crashes := 0, rescue := 0 } }, ⟨b.kv.crashes, b.forced, b.kv.rescue == 1⟩)

/-- `rescue_unclear()`: the OTA download failed, nothing was installed -/
def unclear (b : Boot) (s : Saved) : Boot :=
  { b with forced := s.forced,
           kv := { crashes := if s.crashes ≠ 0 then s.crashes else b.kv.crashes,
                   rescue := if s.kv then 1 else b.kv.rescue } }

/-- the bug: `rescue on`, `rescue off`, normal reboot ended in rescue mode -/
example : (boot (clearOld (on (boot ⟨0, 0⟩ false))).kv false).active = true := by decide

/-- since 0.33.3: after `rescue off` or an OTA, whatever came before, the next clean boot is normal -/
theorem clear_then_boot_is_normal (b : Boot) : (boot (clear b).1.kv false).active = false := by
  simp [clear, boot, RESCUE_AFTER]

/-- a failed OTA leaves the flash as it was before the download (crash count and the rescue flag) -/
theorem failed_ota_restores_kv (b : Boot) (h : b.kv.rescue ≤ 1) :
    (unclear (clear b).1 (clear b).2).kv = b.kv := by
  cases b with
  | mk kv forced active =>
    cases kv with
    | mk c r =>
      simp only [clear, unclear]
      rcases Nat.le_one_iff_eq_zero_or_eq_one.mp h with h | h <;> subst h <;> by_cases hc : c = 0 <;> simp [hc]

/-- and it takes exactly three crash resets in a row from a clean state to enter rescue mode -/
theorem three_crashes :
    let b1 := boot ⟨0, 0⟩ true; let b2 := boot b1.kv true; let b3 := boot b2.kv true
    b1.active = false ∧ b2.active = false ∧ b3.active = true := by decide

end Freebell.Rescue
