/-!
# risk_vault, modelled in Lean

A model of `src/lib.rs`. Each function below follows the Rust function of the same name, check by check and
in the same order. `Outcome.panic` stands for a Rust panic, so "it never panics" is something to prove
rather than something assumed.

What a proof here covers: this model. It does not cover the Rust compiler, the Anchor layer around the crate,
or a deployed program. If `src/lib.rs` changes, this file has to change with it.
-/

namespace RiskVault

def MAX_TRADE : Nat := 500000000
def MAX_DAILY : Nat := 2000000000
def MAX_DAILY_LOSS : Nat := 1000000000
def DAY_SECONDS : Int := 86400

def u64Max : Nat := 18446744073709551615
def i64Max : Int := 9223372036854775807

/-- A public key. Only equality matters here. -/
abbrev Key := Nat

structure Vault where
  owner : Key
  agent : Key
  balance : Nat
  dayStart : Int
  spentToday : Nat
  lossToday : Nat
  tripped : Bool
  paused : Bool

inductive VaultError where
  | Unauthorized | Paused | Tripped | ZeroAmount | OverTradeCap | OverDailyCap
  | InsufficientBalance | Overflow | ClockWentBackwards

/-- What a call does: panic, return `Ok` with a new state, or return `Err` and leave some state behind. -/
inductive Outcome where
  | panic
  | ok (after : Vault)
  | err (after : Vault) (e : VaultError)

/-- `u64::checked_add`. -/
def checkedAdd (a b : Nat) : Option Nat := if a + b ≤ u64Max then some (a + b) else none
/-- `u64::saturating_add`. -/
def saturatingAdd (a b : Nat) : Nat := min (a + b) u64Max
/-- Plain `a - b` on `u64`. With `overflow-checks = true` it panics when `b > a`. -/
def plainSub (a b : Nat) : Option Nat := if b ≤ a then some (a - b) else none
/-- `i64::saturating_sub`, for `a ≥ b`. -/
def saturatingSub (a b : Int) : Int := min (a - b) i64Max

def new (owner agent : Key) (now : Int) : Vault :=
  { owner, agent, balance := 0, dayStart := now, spentToday := 0, lossToday := 0, tripped := false, paused := false }

/-- Rolls the daily window forward. `none` is `Err(ClockWentBackwards)`. -/
def roll (v : Vault) (now : Int) : Option Vault :=
  if now < v.dayStart then none
  else if saturatingSub now v.dayStart ≥ DAY_SECONDS then
    some { v with dayStart := now, spentToday := 0, lossToday := 0 }
  else some v

def deposit (v : Vault) (amount : Nat) : Outcome :=
  if amount = 0 then .err v .ZeroAmount
  else match checkedAdd v.balance amount with
    | none => .err v .Overflow
    | some b => .ok { v with balance := b }

def withdraw (v : Vault) (signer : Key) (amount : Nat) : Outcome :=
  if signer ≠ v.owner then .err v .Unauthorized
  else if amount = 0 then .err v .ZeroAmount
  else if amount > v.balance then .err v .InsufficientBalance
  else match plainSub v.balance amount with
    | none => .panic
    | some b => .ok { v with balance := b }

def agentSpend (v : Vault) (signer : Key) (amount : Nat) (now : Int) : Outcome :=
  if signer ≠ v.agent then .err v .Unauthorized
  else if v.paused then .err v .Paused
  else if v.tripped then .err v .Tripped
  else if amount = 0 then .err v .ZeroAmount
  else if amount > MAX_TRADE then .err v .OverTradeCap
  else match roll v now with
    | none => .err v .ClockWentBackwards
    | some next => match checkedAdd next.spentToday amount with
      | none => .err v .Overflow
      | some spent =>
        if spent > MAX_DAILY then .err v .OverDailyCap
        else if amount > next.balance then .err v .InsufficientBalance
        else match plainSub next.balance amount with
          | none => .panic
          | some b => .ok { next with spentToday := spent, balance := b }

def agentSettle (v : Vault) (signer : Key) (proceeds cost : Nat) (now : Int) : Outcome :=
  if signer ≠ v.agent then .err v .Unauthorized
  else match roll v now with
    | none => .err v .ClockWentBackwards
    | some next => match checkedAdd next.balance proceeds with
      | none => .err v .Overflow
      | some b =>
        if proceeds < cost then match plainSub cost proceeds with
          | none => .panic
          | some lost =>
            let loss := saturatingAdd next.lossToday lost
            .ok { next with balance := b, lossToday := loss, tripped := next.tripped || decide (loss ≥ MAX_DAILY_LOSS) }
        else .ok { next with balance := b }

def setPaused (v : Vault) (signer : Key) (paused : Bool) : Outcome :=
  if signer ≠ v.owner then .err v .Unauthorized else .ok { v with paused }

def resetBreaker (v : Vault) (signer : Key) : Outcome :=
  if signer ≠ v.owner then .err v .Unauthorized else .ok { v with tripped := false, lossToday := 0 }

/-- One call to any public method, with any arguments. -/
inductive Call where
  | deposit (amount : Nat)
  | withdraw (signer : Key) (amount : Nat)
  | agentSpend (signer : Key) (amount : Nat) (now : Int)
  | agentSettle (signer : Key) (proceeds cost : Nat) (now : Int)
  | setPaused (signer : Key) (paused : Bool)
  | resetBreaker (signer : Key)

def run (v : Vault) : Call → Outcome
  | .deposit a => deposit v a
  | .withdraw s a => withdraw v s a
  | .agentSpend s a n => agentSpend v s a n
  | .agentSettle s p c n => agentSettle v s p c n
  | .setPaused s p => setPaused v s p
  | .resetBreaker s => resetBreaker v s

/-- The vault after a call. A panic aborts the transaction, so the state stays as it was. -/
def stateAfter (v : Vault) (c : Call) : Vault :=
  match run v c with
  | .panic => v
  | .ok v' => v'
  | .err v' _ => v'

/-- The vault after any list of calls. -/
def runAll (v : Vault) (calls : List Call) : Vault := calls.foldl stateAfter v

/-! ## The requirements in SPEC.md, one theorem each -/

/-- R-1. No call panics, whatever the arguments and whatever the state. -/
theorem no_panic (v : Vault) (c : Call) : run v c ≠ .panic := by
  cases c <;> simp only [run, deposit, withdraw, agentSpend, agentSettle, setPaused, resetBreaker, plainSub] <;>
    (repeat' split) <;> simp_all <;> omega

/-- R-4. A call that returns `Err` leaves the vault exactly as it was. -/
theorem error_is_noop (v v' : Vault) (c : Call) (e : VaultError) (h : run v c = .err v' e) : v' = v := by
  cases c <;> simp only [run, deposit, withdraw, agentSpend, agentSettle, setPaused, resetBreaker] at h <;>
    (repeat' split at h) <;> simp_all

/-- What rolling the window can and cannot change. -/
theorem roll_facts (v n : Vault) (now : Int) (h : roll v now = some n) :
    n.balance = v.balance ∧ (n.spentToday = v.spentToday ∨ n.spentToday = 0) ∧ v.dayStart ≤ n.dayStart ∧
    n.tripped = v.tripped := by
  simp only [roll] at h
  (repeat' split at h) <;> simp_all <;> subst h <;> simp_all <;> omega

/-- To show something about the state after a call, show it for the state before and for every `Ok`. -/
theorem after_call (P : Vault → Prop) (v : Vault) (c : Call) (before : P v)
    (ok : ∀ v', run v c = .ok v' → P v') : P (stateAfter v c) := by
  simp only [stateAfter]
  split
  · exact before
  · exact ok _ ‹_›
  · rename_i h; rw [error_is_noop _ _ _ _ h]; exact before

/-- What a successful spend leaves behind. -/
theorem spend_ok (v v' : Vault) (signer : Key) (amount : Nat) (now : Int)
    (h : agentSpend v signer amount now = .ok v') :
    ∃ n, roll v now = some n ∧ n.spentToday + amount ≤ MAX_DAILY ∧ amount ≤ n.balance ∧
      v' = { n with spentToday := n.spentToday + amount, balance := n.balance - amount } := by
  simp only [agentSpend, checkedAdd, plainSub] at h
  cases hr : roll v now with
  | none => simp only [hr] at h; (repeat' split at h) <;> simp_all
  | some n =>
    refine ⟨n, rfl, ?_⟩
    simp only [hr] at h
    (repeat' split at h) <;> simp_all <;> omega

/-- What a successful settlement leaves behind. -/
theorem settle_ok (v v' : Vault) (signer : Key) (proceeds cost : Nat) (now : Int)
    (h : agentSettle v signer proceeds cost now = .ok v') :
    ∃ n, roll v now = some n ∧ v'.balance = n.balance + proceeds ∧ v'.spentToday = n.spentToday ∧
      v'.dayStart = n.dayStart ∧ (n.tripped = true → v'.tripped = true) := by
  simp only [agentSettle, checkedAdd, plainSub] at h
  cases hr : roll v now with
  | none => simp only [hr] at h; (repeat' split at h) <;> simp_all
  | some n =>
    refine ⟨n, rfl, ?_⟩
    simp only [hr] at h
    (repeat' split at h) <;> simp_all <;> subst h <;> simp_all

/-- The facts about one successful call that the requirements below need. -/
theorem ok_facts (v v' : Vault) (c : Call) (h : run v c = .ok v') :
    (v.spentToday ≤ MAX_DAILY → v'.spentToday ≤ MAX_DAILY) ∧ v.dayStart ≤ v'.dayStart ∧
    (v.tripped = true → c ≠ .resetBreaker v.owner → v'.tripped = true) := by
  cases c with
  | agentSpend s a now =>
    obtain ⟨n, hr, hs, _, rfl⟩ := spend_ok _ _ _ _ _ h
    have := roll_facts _ _ _ hr
    exact ⟨fun _ => hs, this.2.2.1, fun ht _ => this.2.2.2.trans ht⟩
  | agentSettle s p c now =>
    obtain ⟨n, hr, _, hs, hd, ht⟩ := settle_ok _ _ _ _ _ _ h
    obtain ⟨_, hs', hd', ht'⟩ := roll_facts _ _ _ hr
    refine ⟨fun hv => ?_, by omega, fun hv _ => ht (ht'.trans hv)⟩
    rcases hs' with e | e <;> omega
  | _ =>
    simp only [run, deposit, withdraw, setPaused, resetBreaker] at h
    (repeat' split at h) <;> simp_all <;> subst h <;> simp_all

/-- R-2. From a new vault, no sequence of calls gets `spentToday` above the daily cap. -/
theorem daily_cap_invariant (owner agent : Key) (now : Int) (calls : List Call) :
    (runAll (new owner agent now) calls).spentToday ≤ MAX_DAILY := by
  suffices ∀ v : Vault, v.spentToday ≤ MAX_DAILY → (runAll v calls).spentToday ≤ MAX_DAILY from
    this _ (by simp [new])
  induction calls with
  | nil => intro v h; simpa [runAll] using h
  | cons c cs ih => intro v h; exact ih _ (after_call (·.spentToday ≤ MAX_DAILY) v c h fun v' hk => (ok_facts v v' c hk).1 h)

/-- R-3. The agent cannot spend more than the trade cap in one call. -/
theorem trade_cap (v : Vault) (signer : Key) (amount : Nat) (now : Int) (h : amount > MAX_TRADE) :
    ∃ e, agentSpend v signer amount now = .err v e ∧
      (signer = v.agent → v.paused = false → v.tripped = false → e = .OverTradeCap) := by
  have : amount ≠ 0 := by omega
  simp only [agentSpend]
  (repeat' split) <;> simp_all

/-- R-5. Only the agent can spend or settle. -/
theorem agent_auth (v : Vault) (signer : Key) (h : signer ≠ v.agent) (amount proceeds cost : Nat) (now : Int) :
    agentSpend v signer amount now = .err v .Unauthorized ∧
    agentSettle v signer proceeds cost now = .err v .Unauthorized := by
  simp [agentSpend, agentSettle, h]

/-- R-6. Only the owner can withdraw, pause or reset the breaker. -/
theorem owner_auth (v : Vault) (signer : Key) (h : signer ≠ v.owner) (amount : Nat) (paused : Bool) :
    withdraw v signer amount = .err v .Unauthorized ∧
    setPaused v signer paused = .err v .Unauthorized ∧
    resetBreaker v signer = .err v .Unauthorized := by
  simp [withdraw, setPaused, resetBreaker, h]

/-- R-7. Once a day's losses reach the limit the breaker is on, it stays on until the owner resets it, and
while it is on the agent cannot spend. -/
theorem breaker_trips (v : Vault) :
    (∀ v' signer proceeds cost now, agentSettle v signer proceeds cost now = .ok v' → proceeds < cost →
      v'.lossToday ≥ MAX_DAILY_LOSS → v'.tripped = true) ∧
    (v.tripped = true → ∀ c, c ≠ .resetBreaker v.owner → (stateAfter v c).tripped = true) ∧
    (v.tripped = true → ∀ signer amount now, ∃ e, agentSpend v signer amount now = .err v e ∧
      (signer = v.agent → v.paused = false → e = .Tripped)) := by
  refine ⟨?_, ?_, ?_⟩
  · intro v' signer proceeds cost now h hlt hloss
    simp only [agentSettle] at h
    (repeat' split at h) <;> simp_all
    subst h; simp_all
  · intro ht c hc
    exact after_call (·.tripped = true) v c ht fun v' hk => (ok_facts v v' c hk).2.2 ht hc
  · intro ht signer amount now
    simp only [agentSpend]
    (repeat' split) <;> simp_all

/-- R-8. While the vault is paused the agent cannot spend. -/
theorem paused_blocks_agent (v : Vault) (h : v.paused = true) (amount : Nat) (now : Int) :
    agentSpend v v.agent amount now = .err v .Paused := by
  simp [agentSpend, h]

/-- R-9. The owner can always take out any nonzero amount up to the balance, paused or tripped or not. -/
theorem owner_exit (v : Vault) (amount : Nat) (h0 : amount ≠ 0) (h : amount ≤ v.balance) :
    withdraw v v.owner amount = .ok { v with balance := v.balance - amount } := by
  have : ¬ amount > v.balance := by omega
  simp [withdraw, plainSub, h0, h, this]

/-- R-10. The balance moves by exactly the amount of the call, and no other call moves it. -/
theorem conservation (v v' : Vault) (c : Call) (h : run v c = .ok v') :
    match c with
    | .deposit a => v'.balance = v.balance + a
    | .withdraw _ a => v'.balance + a = v.balance
    | .agentSpend _ a _ => v'.balance + a = v.balance
    | .agentSettle _ p _ _ => v'.balance = v.balance + p
    | .setPaused _ _ => v'.balance = v.balance
    | .resetBreaker _ => v'.balance = v.balance := by
  cases c with
  | agentSpend s a now =>
    obtain ⟨n, hr, _, hb, rfl⟩ := spend_ok _ _ _ _ _ h
    have := (roll_facts _ _ _ hr).1
    simp only; omega
  | agentSettle s p c now =>
    obtain ⟨n, hr, hb, _⟩ := settle_ok _ _ _ _ _ _ h
    have := (roll_facts _ _ _ hr).1
    simp only; omega
  | _ =>
    simp only [run, deposit, withdraw, setPaused, resetBreaker, checkedAdd, plainSub] at h
    (repeat' split at h) <;> simp_all <;> subst h <;> simp_all <;> omega

/-- R-11. The day window never moves back, and the agent cannot act with a clock from before it. -/
theorem window_monotone (v : Vault) :
    (∀ c, v.dayStart ≤ (stateAfter v c).dayStart) ∧
    (∀ signer amount now, now < v.dayStart → ∃ e, agentSpend v signer amount now = .err v e) ∧
    (∀ proceeds cost now, now < v.dayStart →
      agentSettle v v.agent proceeds cost now = .err v .ClockWentBackwards) := by
  refine ⟨?_, ?_, ?_⟩
  · intro c
    exact after_call (v.dayStart ≤ ·.dayStart) v c (Int.le_refl _) fun v' hk => (ok_facts v v' c hk).2.1
  · intro signer amount now h
    simp only [agentSpend, roll, h, ite_true]
    (repeat' split) <;> simp_all
  · intro proceeds cost now h
    simp [agentSettle, roll, h]

end RiskVault
