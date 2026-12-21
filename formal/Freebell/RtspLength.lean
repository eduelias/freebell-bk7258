import Std.Tactic.BVDecide
/-!
# RTSP request length check (`src/rtsp.c`, `process_rx`)

`hl` = header length incl. the blank line, `cl` = the parsed `Content-Length`, both C `int`
(modelled as `BitVec 32`, two's complement). The rx buffer holds `sizeof(c->rx) - 1 = 1535` bytes,
and the code only gets here with `0 < hl <= 1535`. After the check, `total = hl + cl` is used as a
length for `memmove`, so it must lie in `0..1535`.
-/

namespace Freebell.RtspLength

abbrev I := BitVec 32
def RX : I := 1535
def sgt (a b : I) : Bool := b.slt a

/-- before 0.33.0: `if (cl < 0 || hl + cl > RX) reject` -/
def acceptsOld (hl cl : I) : Bool := !(cl.slt 0 || sgt (hl + cl) RX)

/-- since 0.33.0: `if (cl < 0 || cl > RX - hl) reject` -/
def accepts (hl cl : I) : Bool := !(cl.slt 0 || sgt cl (RX - hl))

def totalOk (hl cl : I) : Bool := !((hl + cl).slt 0) && !(sgt (hl + cl) RX)

/-- The old check let `Content-Length: 2147483647` through with a negative total (a hard fault). -/
example : acceptsOld 50 0x7fffffff = true ∧ totalOk 50 0x7fffffff = false := by decide

/-- The new check is sound for every `int` Content-Length. -/
theorem accepts_sound :
    ∀ hl cl : I, sgt hl 0 = true → sgt hl RX = false → accepts hl cl = true → totalOk hl cl = true := by
  unfold accepts totalOk sgt RX
  bv_decide

/-- ...and rejects nothing that fits (no request that used to work is refused now). -/
theorem accepts_complete :
    ∀ hl cl : I, sgt hl 0 = true → sgt hl RX = false → cl.slt 0 = false → totalOk hl cl = true →
      accepts hl cl = true := by
  unfold accepts totalOk sgt RX
  bv_decide

end Freebell.RtspLength
