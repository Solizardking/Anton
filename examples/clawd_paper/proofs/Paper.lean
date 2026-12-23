/-!
# The theorems behind the CLAWD paper

Each theorem here is cited by name in `docs/CLAWD_PAPER.md`. They are about small models of the ideas in the paper.
They say nothing about a deployed program, a price, or a network that has not been built.
-/

namespace Paper

/-! ## Supply: a mint without a mint authority -/

/-- What the paper needs to know about a token mint. -/
structure Mint where
  supply : Nat
  /-- `none` is what `mintAuthority: null` means on chain. -/
  authority : Option Nat

inductive TokenCall where
  | mintTo (signer amount : Nat)
  | burn (amount : Nat)
  | transfer (amount : Nat)
  /-- Only the current authority can name another one. -/
  | setAuthority (signer : Nat) (next : Option Nat)

/-- A call that is not allowed changes nothing. -/
def Mint.step (m : Mint) : TokenCall → Mint
  | .mintTo signer amount => if m.authority = some signer then { m with supply := m.supply + amount } else m
  | .burn amount => if amount ≤ m.supply then { m with supply := m.supply - amount } else m
  | .transfer _ => m
  | .setAuthority signer next => if m.authority = some signer then { m with authority := next } else m

/-- Once the authority is gone, no list of calls raises the supply or brings the authority back. -/
theorem supply_never_grows (m : Mint) (h : m.authority = none) (calls : List TokenCall) :
    (calls.foldl Mint.step m).supply ≤ m.supply ∧ (calls.foldl Mint.step m).authority = none := by
  induction calls generalizing m with
  | nil => exact ⟨Nat.le_refl _, h⟩
  | cons c cs ih =>
    have hs : (m.step c).supply ≤ m.supply ∧ (m.step c).authority = none := by
      cases c <;> simp only [Mint.step, h] <;> (try split) <;> simp_all
    have := ih (m.step c) hs.2
    exact ⟨Nat.le_trans this.1 hs.1, this.2⟩

/-- The converse, for honesty: while someone holds the authority, there is no cap at all. -/
theorem authority_means_no_cap (m : Mint) (signer cap : Nat) (h : m.authority = some signer) :
    ∃ call, (m.step call).supply > cap :=
  ⟨.mintTo signer (cap + 1), by simp only [Mint.step, h, ite_true]; omega⟩

/-! ## The issuance table of the first edition -/

/-- Yearly issuance in the first edition, in CLAWD: 2.1, 1.05 and 0.525 billion, then nothing. -/
def firstEditionIssuance (year : Nat) : Nat :=
  if year < 4 then 2100000000 else if year < 8 then 1050000000 else if year < 12 then 525000000 else 0

def issuedAfter : Nat → Nat
  | 0 => 0
  | n + 1 => issuedAfter n + firstEditionIssuance n

/-- That table stops at 14.7 billion. It never reaches the 21 billion that the same page promised. -/
theorem first_edition_falls_short : ∀ years, issuedAfter years ≤ 14700000000 := by
  have tail : ∀ k, issuedAfter (12 + k) = 14700000000 := by
    intro k
    induction k with
    | zero => rfl
    | succ k ih =>
      show issuedAfter (12 + k) + firstEditionIssuance (12 + k) = _
      rw [ih, firstEditionIssuance]
      split <;> (try split) <;> (try split) <;> omega
  intro years
  by_cases h : years < 12
  · have : years = 0 ∨ years = 1 ∨ years = 2 ∨ years = 3 ∨ years = 4 ∨ years = 5 ∨ years = 6 ∨ years = 7 ∨ years = 8 ∨
      years = 9 ∨ years = 10 ∨ years = 11 := by omega
    rcases this with h | h | h | h | h | h | h | h | h | h | h | h <;> subst h <;> decide
  · obtain ⟨k, rfl⟩ : ∃ k, years = 12 + k := ⟨years - 12, by omega⟩
    exact Nat.le_of_eq (tail k)

/-! ## Issuance that does add up -/

/-- What `eras` eras of four years issue, when a year starts at `first` and halves with each era. -/
def halvingIssuance (first : Nat) : Nat → Nat
  | 0 => 0
  | n + 1 => halvingIssuance first n + 4 * (first / 2 ^ n)

/-- Halving every four years never issues more than eight times the first year, however long it runs. -/
theorem halving_has_a_limit (first eras : Nat) : halvingIssuance first eras ≤ 8 * first := by
  suffices halvingIssuance first eras + 8 * (first / 2 ^ eras) ≤ 8 * first from Nat.le_trans (Nat.le_add_right _ _) this
  induction eras with
  | zero => simp [halvingIssuance]
  | succ n ih =>
    have half : first / 2 ^ (n + 1) = first / 2 ^ n / 2 := by rw [Nat.pow_succ, Nat.div_div_eq_div_mul]
    simp only [halvingIssuance]
    omega

/-- So 2.625 billion in the first year is the start that stays within 21 billion for ever. -/
theorem halving_stays_under_cap (eras : Nat) : halvingIssuance 2625000000 eras ≤ 21000000000 :=
  halving_has_a_limit 2625000000 eras

/-! ## Finality: how much stake must sign -/

/-- Two groups that hold `a` and `b` out of `total` stake share at least `a + b - total`. This is that count. -/
def sharedAtLeast (a b total : Nat) : Nat := a + b - total

/-- If finality needs more than two thirds of the stake, any two final decisions share more than a third of it. So two
conflicting ones need more than a third of all stake to have signed both, which is the part that gets slashed. -/
theorem two_thirds_overlap (a b total : Nat) (ha : 3 * a > 2 * total) (hb : 3 * b > 2 * total) :
    3 * sharedAtLeast a b total > total := by
  unfold sharedAtLeast; omega

/-- With the 33% of the first edition, two conflicting decisions can both be final without one double vote. -/
theorem one_third_is_not_enough : ∃ a b total, 100 * a ≥ 33 * total ∧ 100 * b ≥ 33 * total ∧ a + b ≤ total ∧ total > 0 :=
  ⟨33, 33, 100, by decide⟩

/-! ## Payments: one deposit, many signed running totals -/

structure Channel where
  deposit : Nat
  claimed : Nat

/-- A voucher carries the running total the payer has signed for. The facilitator accepts it only when it is higher than
the last one and covered by the deposit. -/
def Channel.accept (c : Channel) (total : Nat) : Channel :=
  if c.claimed < total ∧ total ≤ c.deposit then { c with claimed := total } else c

/-- Whatever vouchers arrive, in whatever order, the claim never goes down and never passes the deposit. -/
theorem voucher_never_overdraws (c : Channel) (h : c.claimed ≤ c.deposit) (vouchers : List Nat) :
    (vouchers.foldl Channel.accept c).claimed ≤ c.deposit ∧ c.claimed ≤ (vouchers.foldl Channel.accept c).claimed := by
  suffices ∀ c : Channel, c.claimed ≤ c.deposit → (vouchers.foldl Channel.accept c).deposit = c.deposit ∧
      (vouchers.foldl Channel.accept c).claimed ≤ c.deposit ∧ c.claimed ≤ (vouchers.foldl Channel.accept c).claimed from
    (this c h).2
  induction vouchers with
  | nil => intro c h; exact ⟨rfl, h, Nat.le_refl _⟩
  | cons v vs ih =>
    intro c h
    have hs : (c.accept v).deposit = c.deposit ∧ (c.accept v).claimed ≤ c.deposit ∧ c.claimed ≤ (c.accept v).claimed := by
      unfold Channel.accept; split <;> simp_all <;> omega
    have := ih (c.accept v) (by omega)
    simp only [List.foldl_cons]
    omega

/-- Sending the same voucher again does nothing. -/
theorem voucher_replay_is_noop (c : Channel) (total : Nat) : (c.accept total).accept total = c.accept total := by
  unfold Channel.accept
  by_cases h : c.claimed < total ∧ total ≤ c.deposit <;> simp [h]

/-! ## Agents: a spending cap that instructions cannot talk their way past -/

structure Budget where
  cap : Nat
  spent : Nat

/-- The check sits in the program, so what the agent was told, or believes, is not an input to it. -/
def Budget.spend (b : Budget) (amount : Nat) : Budget := if b.spent + amount ≤ b.cap then { b with spent := b.spent + amount } else b

theorem agent_stays_in_budget (b : Budget) (h : b.spent ≤ b.cap) (requests : List Nat) :
    (requests.foldl Budget.spend b).spent ≤ b.cap := by
  suffices ∀ b : Budget, b.spent ≤ b.cap → (requests.foldl Budget.spend b).cap = b.cap ∧ (requests.foldl Budget.spend b).spent ≤ b.cap from
    (this b h).2
  induction requests with
  | nil => intro b h; exact ⟨rfl, h⟩
  | cons r rs ih =>
    intro b h
    have hs : (b.spend r).cap = b.cap ∧ (b.spend r).spent ≤ b.cap := by unfold Budget.spend; split <;> simp_all
    have := ih (b.spend r) (by omega)
    simp only [List.foldl_cons]
    omega

/-! ## The Son of Anton vault

The bookkeeping of `execute_trade` in `son_of_anton_program` at commit 6739080. Its exchange call is not written yet, so
this is accounting, not a trade. -/

def u64Max : Nat := 18446744073709551615

structure Vault where
  balance : Nat
  nonce : Nat
  volume : Nat
  trades : Nat
  agents : List Nat

def Vault.trade (v : Vault) (agent amount expected : Nat) : Option Vault :=
  if agent ∈ v.agents ∧ expected = v.nonce ∧ 0 < amount ∧ amount ≤ v.balance ∧ v.volume + amount ≤ u64Max ∧
      v.trades + 1 ≤ u64Max ∧ v.nonce + 1 ≤ u64Max then
    some { v with balance := v.balance - amount, nonce := v.nonce + 1, volume := v.volume + amount, trades := v.trades + 1 }
  else none

/-- Only a registered agent gets a trade through. -/
theorem only_agents_trade (v after : Vault) (agent amount expected : Nat) (h : v.trade agent amount expected = some after) :
    agent ∈ v.agents := by
  unfold Vault.trade at h
  split at h
  · rename_i c; exact c.1
  · cases h

/-- After a trade, nothing signed for the same nonce goes through, whoever sends it and whatever the amount. -/
theorem trade_cannot_be_replayed (v after : Vault) (agent amount expected : Nat) (h : v.trade agent amount expected = some after)
    (agent' amount' : Nat) : after.trade agent' amount' expected = none := by
  unfold Vault.trade at h
  split at h
  · rename_i c
    cases h
    unfold Vault.trade
    split
    · rename_i c'
      have now : expected = v.nonce := c.2.1
      have later : expected = v.nonce + 1 := c'.2.1
      omega
    · rfl
  · cases h

/-- What leaves the balance is exactly what is added to the volume. -/
theorem trade_books_balance (v after : Vault) (agent amount expected : Nat) (h : v.trade agent amount expected = some after) :
    after.balance + after.volume = v.balance + v.volume ∧ after.balance < v.balance := by
  unfold Vault.trade at h
  split at h
  · rename_i c; cases h; simp only; omega
  · cases h

end Paper
