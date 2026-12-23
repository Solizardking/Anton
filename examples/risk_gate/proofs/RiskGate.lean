/-!
# risk_gate, modelled in Lean

One clock cycle of `risk_gate.sv`. Registers hold natural numbers, and `loss_total` saturates at the largest 32-bit
value, as in the circuit. A proof here is about this model, not about a synthesised netlist, timing or metastability.
-/

namespace RiskGate

def MAX_NOTIONAL : Nat := 500000
def MAX_WINDOW_SPEND : Nat := 2000000
def MAX_LOSS : Nat := 1000000
/-- The largest value a 32-bit register holds. -/
def u32Max : Nat := 4294967295

/-- The registers, which are also the outputs. -/
structure Regs where
  grant : Bool
  grantAmt : Nat
  tripped : Bool
  spent : Nat
  lossTotal : Nat

structure Inputs where
  windowTick : Bool
  reqValid : Bool
  reqNotional : Nat
  lossValid : Bool
  lossAmt : Nat
  ownerReset : Bool

/-- The state after a cycle with `rst_n` low. -/
def reset : Regs := { grant := false, grantAmt := 0, tripped := false, spent := 0, lossTotal := 0 }

def spentBase (r : Regs) (i : Inputs) : Nat := if i.windowTick then 0 else r.spent

/-- The signal `ok`: this cycle's request is granted. -/
def ok (r : Regs) (i : Inputs) : Prop :=
  i.reqValid = true ∧ r.tripped = false ∧ i.reqNotional ≠ 0 ∧ i.reqNotional ≤ MAX_NOTIONAL ∧
    spentBase r i + i.reqNotional ≤ MAX_WINDOW_SPEND

instance (r : Regs) (i : Inputs) : Decidable (ok r i) := by unfold ok; infer_instance

/-- One rising edge of `clk` with `rst_n` high. -/
def step (r : Regs) (i : Inputs) : Regs where
  grant := decide (ok r i)
  grantAmt := if ok r i then i.reqNotional else 0
  spent := if ok r i then spentBase r i + i.reqNotional else spentBase r i
  tripped := if i.ownerReset then false
    else if i.lossValid then r.tripped || decide (r.lossTotal + i.lossAmt ≥ MAX_LOSS) else r.tripped
  lossTotal := if i.ownerReset then 0
    else if i.lossValid then min (r.lossTotal + i.lossAmt) u32Max else r.lossTotal

/-- The registers after any inputs, starting from a reset. -/
def run (inputs : List Inputs) : Regs := inputs.foldl step reset

/-! ## The rules in SPEC.md, one theorem each -/

/-- R-1. Whatever is granted is nonzero and within the cap. -/
theorem trade_cap (r : Regs) (i : Inputs) (h : (step r i).grant = true) :
    (step r i).grantAmt ≠ 0 ∧ (step r i).grantAmt ≤ MAX_NOTIONAL := by
  have hk : ok r i := by simpa [step] using h
  simp only [step, hk, ite_true]
  exact ⟨hk.2.2.1, hk.2.2.2.1⟩

theorem window_step (r : Regs) (i : Inputs) (h : r.spent ≤ MAX_WINDOW_SPEND) : (step r i).spent ≤ MAX_WINDOW_SPEND := by
  simp only [step]
  split
  · rename_i hk; exact hk.2.2.2.2
  · simp only [spentBase]; split <;> omega

/-- R-2. From a reset, no inputs get the window spend above its cap. -/
theorem window_cap (inputs : List Inputs) : (run inputs).spent ≤ MAX_WINDOW_SPEND := by
  suffices ∀ r : Regs, r.spent ≤ MAX_WINDOW_SPEND → (inputs.foldl step r).spent ≤ MAX_WINDOW_SPEND from
    this reset (by simp [reset])
  induction inputs with
  | nil => intro r h; exact h
  | cons i is ih => intro r h; exact ih _ (window_step r i h)

/-- R-3. Nothing is granted while the breaker is on. -/
theorem breaker_blocks (r : Regs) (i : Inputs) (h : r.tripped = true) : (step r i).grant = false := by
  simp [step, ok, h]

/-- R-4. The breaker stays on until the owner resets it. -/
theorem breaker_sticks (r : Regs) (i : Inputs) (h : r.tripped = true) (ho : i.ownerReset = false) :
    (step r i).tripped = true := by
  simp [step, h, ho]

/-- R-5. Reaching the loss limit turns the breaker on. -/
theorem breaker_trips (r : Regs) (i : Inputs) (hv : i.lossValid = true) (ho : i.ownerReset = false)
    (h : r.lossTotal + i.lossAmt ≥ MAX_LOSS) : (step r i).tripped = true := by
  simp [step, hv, ho, h]

/-- R-6. A request is granted exactly when every condition in the rule held one cycle earlier. -/
theorem grant_is_exact (r : Regs) (i : Inputs) :
    (step r i).grant = true ↔
      i.reqValid = true ∧ r.tripped = false ∧ i.reqNotional ≠ 0 ∧ i.reqNotional ≤ MAX_NOTIONAL ∧
        (if i.windowTick then 0 else r.spent) + i.reqNotional ≤ MAX_WINDOW_SPEND := by
  exact decide_eq_true_iff

/-- R-7. Recorded losses never go down on their own. The register never holds more than 32 bits can. -/
theorem no_wrap_loss (r : Regs) (i : Inputs) (hr : r.lossTotal ≤ u32Max) (ho : i.ownerReset = false) :
    r.lossTotal ≤ (step r i).lossTotal ∧ (step r i).lossTotal ≤ u32Max := by
  cases hv : i.lossValid <;> simp [step, ho, hv] <;> omega

end RiskGate
