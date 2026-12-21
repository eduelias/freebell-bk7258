/-- `allBelow f n`: `f k` holds for every `k < n` (checked by evaluation, see `native_decide` in the proofs). -/
def allBelow (f : Nat → Bool) : Nat → Bool
  | 0 => true
  | n + 1 => f n && allBelow f n
