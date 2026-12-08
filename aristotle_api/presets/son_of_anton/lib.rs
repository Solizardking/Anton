use anchor_lang::prelude::*;

declare_id!("2eAYPYKbawLyNjEBiuzmXCsiAmKggKvyVLdTf98xubjf");

pub const MAX_AGENTS: usize = 8;
pub const VAULT_SEED: &[u8] = b"anton_vault";

#[program]
pub mod son_of_anton_program {
    use super::*;

    /// Initialize a new Anton vault. `anton_seed` is the vault identity nonce —
    /// it derives the PDA so every unique seed produces a distinct, deterministic
    /// vault address. Two vaults with different seeds are completely independent.
    pub fn initialize(ctx: Context<Initialize>, anton_seed: u64) -> Result<()> {
        let vault = &mut ctx.accounts.vault;
        vault.authority = ctx.accounts.authority.key();
        vault.balance = 0;
        vault.anton_seed = anton_seed;
        vault.trade_nonce = 0;
        vault.total_volume = 0;
        vault.trade_count = 0;
        vault.last_trade_ts = 0;
        vault.bump = ctx.bumps.vault;
        msg!("Son of Anton: Online. Seed [{}]. Watching.", anton_seed);
        Ok(())
    }

    /// Add an authorized agent pubkey to the vault's on-chain allowlist.
    pub fn add_agent(ctx: Context<ManageAgent>, agent_key: Pubkey) -> Result<()> {
        let vault = &mut ctx.accounts.vault;
        require!(vault.agents.len() < MAX_AGENTS, AntonError::AgentRegistryFull);
        require!(!vault.agents.contains(&agent_key), AntonError::AgentAlreadyRegistered);
        vault.agents.push(agent_key);
        msg!("Anton: Agent {} authorized.", agent_key);
        Ok(())
    }

    /// Remove an agent from the vault's allowlist.
    pub fn remove_agent(ctx: Context<ManageAgent>, agent_key: Pubkey) -> Result<()> {
        let vault = &mut ctx.accounts.vault;
        let idx = vault
            .agents
            .iter()
            .position(|k| *k == agent_key)
            .ok_or(AntonError::AgentNotFound)?;
        vault.agents.swap_remove(idx);
        msg!("Anton: Agent {} deauthorized.", agent_key);
        Ok(())
    }

    /// Deposit lamports into the vault via CPI to System Program.
    pub fn deposit(ctx: Context<Deposit>, amount: u64) -> Result<()> {
        require!(amount > 0, AntonError::ZeroAmount);
        let ix = anchor_lang::solana_program::system_instruction::transfer(
            &ctx.accounts.depositor.key(),
            &ctx.accounts.vault.key(),
            amount,
        );
        anchor_lang::solana_program::program::invoke(
            &ix,
            &[
                ctx.accounts.depositor.to_account_info(),
                ctx.accounts.vault.to_account_info(),
            ],
        )?;
        ctx.accounts.vault.balance = ctx
            .accounts
            .vault
            .balance
            .checked_add(amount)
            .ok_or(AntonError::Overflow)?;
        msg!("Anton: Vault funded +{} lamports.", amount);
        Ok(())
    }

    /// Autonomous trade execution. Only callable by an on-chain authorized agent.
    ///
    /// `expected_nonce` must equal the vault's current `trade_nonce`. After a
    /// successful trade the nonce increments by one, so the same signed payload
    /// can never be replayed against this vault — each trade consumes its slot.
    pub fn execute_trade(
        ctx: Context<ExecuteTrade>,
        amount: u64,
        token_address: Pubkey,
        expected_nonce: u64,
    ) -> Result<()> {
        let vault = &mut ctx.accounts.vault;

        // Only registered agents may trigger trades
        require!(
            vault.agents.contains(&ctx.accounts.agent.key()),
            AntonError::UnauthorizedOrganism
        );

        // Nonce gate — prevents replay of any previously-signed trade instruction
        require!(expected_nonce == vault.trade_nonce, AntonError::InvalidTradeNonce);

        require!(amount > 0, AntonError::ZeroAmount);
        require!(vault.balance >= amount, AntonError::InsufficientFunds);

        vault.balance = vault.balance.checked_sub(amount).ok_or(AntonError::InsufficientFunds)?;
        vault.total_volume = vault.total_volume.checked_add(amount).ok_or(AntonError::Overflow)?;
        vault.trade_count = vault.trade_count.checked_add(1).ok_or(AntonError::Overflow)?;
        vault.last_trade_ts = Clock::get()?.unix_timestamp;

        // Advance nonce — next trade must provide trade_nonce + 1
        vault.trade_nonce = vault.trade_nonce.checked_add(1).ok_or(AntonError::Overflow)?;

        // In production: CPI to Jupiter/Raydium/DFlow goes here
        msg!(
            "Anton: Trade #{} — {} lamports → {}. Nonce now {}.",
            vault.trade_count,
            amount,
            token_address,
            vault.trade_nonce
        );
        Ok(())
    }

    /// Emergency purge: close the vault and reclaim all lamports to authority.
    pub fn purge(ctx: Context<Purge>) -> Result<()> {
        msg!(
            "Anton: Protocol Purge. Trades: {}. Volume: {}. Keys burning.",
            ctx.accounts.vault.trade_count,
            ctx.accounts.vault.total_volume,
        );
        Ok(())
    }
}

#[account]
pub struct Vault {
    pub authority: Pubkey,   // 32  — owner / operator key
    pub balance: u64,        // 8   — tracked lamport balance
    pub anton_seed: u64,     // 8   — PDA derivation nonce / vault identity
    pub trade_nonce: u64,    // 8   — monotonic replay-protection counter
    pub total_volume: u64,   // 8   — cumulative lamports traded across all trades
    pub trade_count: u64,    // 8   — number of completed trades
    pub last_trade_ts: i64,  // 8   — unix timestamp of last trade
    pub bump: u8,            // 1   — PDA bump seed cached at init
    pub agents: Vec<Pubkey>, // 4 + 32 * MAX_AGENTS — authorized agent allowlist
}

impl Vault {
    pub const LEN: usize = 8           // anchor discriminator
        + 32 + 8 + 8 + 8 + 8 + 8 + 8  // fixed fields
        + 1                             // bump
        + 4 + 32 * MAX_AGENTS;          // agents vec (len prefix + slots)
}

#[derive(Accounts)]
#[instruction(anton_seed: u64)]
pub struct Initialize<'info> {
    #[account(
        init,
        payer = authority,
        space = Vault::LEN,
        seeds = [VAULT_SEED, authority.key().as_ref(), &anton_seed.to_le_bytes()],
        bump,
    )]
    pub vault: Account<'info, Vault>,
    #[account(mut)]
    pub authority: Signer<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct ManageAgent<'info> {
    #[account(mut, has_one = authority)]
    pub vault: Account<'info, Vault>,
    pub authority: Signer<'info>,
}

#[derive(Accounts)]
pub struct Deposit<'info> {
    #[account(mut)]
    pub vault: Account<'info, Vault>,
    #[account(mut)]
    pub depositor: Signer<'info>,
    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct ExecuteTrade<'info> {
    #[account(mut)]
    pub vault: Account<'info, Vault>,
    pub agent: Signer<'info>,
}

#[derive(Accounts)]
pub struct Purge<'info> {
    #[account(mut, close = authority, has_one = authority)]
    pub vault: Account<'info, Vault>,
    #[account(mut)]
    pub authority: Signer<'info>,
}

#[error_code]
pub enum AntonError {
    #[msg("Access Denied: Biological lifeform detected.")]
    UnauthorizedOrganism,
    #[msg("Unauthorized Access.")]
    UnauthorizedAccess,
    #[msg("Insufficient funds in vault.")]
    InsufficientFunds,
    #[msg("Trade nonce mismatch — possible replay attack detected.")]
    InvalidTradeNonce,
    #[msg("Agent registry is full (max 8 agents).")]
    AgentRegistryFull,
    #[msg("Agent not found in registry.")]
    AgentNotFound,
    #[msg("Agent is already registered.")]
    AgentAlreadyRegistered,
    #[msg("Amount must be greater than zero.")]
    ZeroAmount,
    #[msg("Arithmetic overflow.")]
    Overflow,
}
