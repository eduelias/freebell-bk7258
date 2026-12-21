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

/-- `rescue_clear()` before 0.32.1 -/
def clearOld (b : Boot) : Boot :=
  let b := { b with kv := { b.kv with crashes := 0 } }
  if b.forced then { b with forced := false, kv := { b.kv with rescue := 0 } } else b

/-- `rescue_clear()` since 0.32.1 (`rescue off`, and before every OTA) -/
def clear (b : Boot) : Boot := { b with forced := false, kv := { crashes := 0, rescue := 0 } }

/-- the bug: `rescue on`, `rescue off`, normal reboot ended in rescue mode -/
example : (boot (clearOld (on (boot ⟨0, 0⟩ false))).kv false).active = true := by decide

/-- since 0.32.1: after `rescue off` or an OTA, whatever came before, the next clean boot is normal -/
theorem clear_then_boot_is_normal (b : Boot) : (boot (clear b).kv false).active = false := by
  simp [clear, boot, RESCUE_AFTER]

/-- and it takes exactly three crash resets in a row from a clean state to enter rescue mode -/
theorem three_crashes :
    let b1 := boot ⟨0, 0⟩ true; let b2 := boot b1.kv true; let b3 := boot b2.kv true
    b1.active = false ∧ b2.active = false ∧ b3.active = true := by decide

end Freebell.Rescue
