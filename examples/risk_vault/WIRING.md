# Wiring the core into an Anchor program

Keep the verified logic in this crate. In `programs/risk_vault/src/lib.rs`:

```rust
use risk_vault::{Vault, VaultError};

pub fn agent_spend(ctx: Context<AgentSpend>, amount: u64) -> Result<()> {
    let now = Clock::get()?.unix_timestamp;
    let mut v: Vault = ctx.accounts.vault.load()?.into();
    v.agent_spend(&ctx.accounts.agent.key().to_bytes(), amount, now).map_err(to_anchor)?;
    // then move exactly `amount` lamports/tokens with a CPI
    ctx.accounts.vault.store(v);
    Ok(())
}
```

The Anchor layer only (de)serializes accounts, checks `Signer`, and does the CPI
for exactly the amount the core approved. Ask Aristotle in a follow-up task to
verify that layer too, with this crate's properties as assumptions.
