# CLAWD Protocol: Sound Money for the Autonomous Economy

**Second edition, 23 December 2026.** This edition replaces the first one. What changed, and why, is in [Appendix B](#appendix-b-what-changed-since-the-first-edition).

## Abstract

Software agents are starting to buy things: a model call, a price feed, a minute of compute. The payments are tiny, there are a great many of them, and nobody is watching each one. Card networks and invoices were not built for that.

This paper describes a payment and safety stack for that kind of buyer. Payments run over HTTP 402 and settle on Solana. Limits on what an agent may spend are enforced by programs, not by the agent's instructions. The rules that matter are proved with Lean, a proof checker, so that "it can't do that" is a theorem and not a promise.

It also describes CLAWD, a token that is live on Solana with a supply nobody can increase, and a possible future network of its own that is only a design. The two are easy to mix up, so this paper marks what it describes with one of four labels.

| Label | What it means |
|-------|---------------|
| **LIVE** | Running on a main network, and checked for this edition |
| **TEST** | Running on a test network, where nothing has real value |
| **MODEL** | Rules written down and proved in Lean. No deployed program is covered |
| **DESIGN** | A proposal. Not built |

Thirteen theorems support this paper. They are listed in [Appendix A](#appendix-a-the-theorems), and anyone can check them on a laptop in under a minute.

## 1. The problem: a buyer that never sleeps

Think about what an agent needs to buy during one task. It might make 10,000 calls at a tenth of a cent each. That is $10 in total, and each call has to be paid for before the seller does the work.

Three things get in the way.

1. **Fees do not shrink with the payment.** A fixed fee of 30 cents is fine on a $40 order. On a tenth of a cent it is 300 times the price.
2. **Accounts assume a person.** Sign-up forms, passwords, cards and monthly invoices all expect somebody to read and click.
3. **Mistakes run at machine speed.** A person who is tricked loses one payment. An agent that is tricked can repeat the mistake thousands of times before anyone looks.

The first two are payment problems. The third is a safety problem, and it is the harder one. A system for agents has to answer all three:

- pay small amounts, often, at a cost that suits them;
- let a program buy with nothing but a key and a balance;
- put a hard limit on the damage when the agent is wrong, fooled or stolen.

## 2. The token as it is today

**LIVE.** $CLAWD is a token on Solana. These are the facts on chain, read on 23 December 2026 at slot 484,913,802.

| Property | Value on chain |
|----------|----------------|
| Mint address | `8cHzQHUS2s2h8TzCmfqPKYiM4dSt4roa3n7MyRLApump` |
| Token program | Token-2022 |
| Supply | 772,666,107.685968 |
| Decimals | 6 |
| Mint authority | None |
| Freeze authority | None |
| Metadata update authority | None |

Anyone can repeat this check. Open the mint address in a Solana explorer, or ask any RPC node for the account.

### What "no mint authority" gives you

A Solana token can only be created by its mint authority. When that field is empty, nobody can create more, and nobody can fill the field in again. Transfers move tokens and burns destroy them, so the supply can only stay the same or go down.

That argument is short enough to prove, and we did. Theorem `supply_never_grows` says that once the authority is gone, no sequence of mint, burn, transfer or authority calls raises the supply or brings the authority back. Its partner, `authority_means_no_cap`, says the opposite about any token that still has one: there is no limit at all.

An empty freeze authority matters for a similar reason. Nobody can freeze a holder's account through it.

### What it does not give you

- **It says nothing about price.** A fixed supply is not a reason for a token to be worth anything.
- **It says nothing about who holds it.** A few large holders can move a market. This paper does not yet list the project's own wallets and their balances. It should, and that is an open item in [section 11](#11-limits-and-open-questions).
- **There is no yield.** The live token has no mining, no staking reward and no interest. The first edition gave a yearly return. No such thing exists.

### What the token is for

Payments on the rails in section 3 are made in dollar stablecoins, not in CLAWD. That is on purpose. A seller who charges a tenth of a cent wants to receive a tenth of a cent, and a token with a moving price cannot promise that.

The token's role today is access. The Clawd gateway asks a wallet to prove that it holds $CLAWD before it issues an API key. Everything else that has been said about its future role is DESIGN.

## 3. Payments over HTTP

**LIVE.** HTTP has had a status code called "402 Payment Required" since the 1990s, and for a long time nothing used it. The x402 standard does. A server answers a request with a price, the client signs a payment, and the client asks again.

```
  Agent                      Seller                  Facilitator        Solana
    |  GET /forecast            |                          |               |
    |-------------------------->|                          |               |
    |  402 + PAYMENT-REQUIRED   |                          |               |
    |<--------------------------|                          |               |
    |  checks price, signs      |                          |               |
    |  GET + PAYMENT-SIGNATURE  |                          |               |
    |-------------------------->|  /verify                 |               |
    |                           |------------------------->|               |
    |                           |  valid                   |               |
    |                           |<-------------------------|               |
    |                           |  /settle                 |  transaction  |
    |                           |------------------------->|-------------->|
    |  200 + PAYMENT-RESPONSE   |  transaction id          |               |
    |<--------------------------|<-------------------------|               |
```

There is no account and no password. The agent needs a key and a balance.

### What is in the offer

In version 2 of the standard, each payment option in a 402 answer has these fields.

| Field | Meaning | What a careful agent does |
|-------|---------|---------------------------|
| `scheme` | How the payment works, such as `exact` | Refuse schemes it does not know |
| `network` | Which chain, by its standard id | Refuse networks its owner did not allow |
| `amount` | The price in the token's smallest unit | Compare with the budget before signing |
| `asset` | The token's address | Match the full address, never the name |
| `payTo` | Who gets paid | Compare with the seller it meant to pay |
| `maxTimeoutSeconds` | How long the offer stands | Treat a late answer as a new decision |

The last column matters more than it looks. The offer comes from the seller, so the agent must treat it as a claim and not as an instruction. A token called "USDC" at the wrong address is worth nothing.

### The facilitator

The facilitator checks a signed payment and puts it on chain, so that a seller does not need to run a node. The one at [x402.wtf](https://x402.wtf) answers for Solana mainnet and devnet, and it lists several other networks. Those are at different stages. Some settle today, some check a payment the buyer has already made, and some wait for funding or for a backend. Its [service guide](https://x402.wtf/SKILL.md) gives the state of each one, and an agent should read that before it relies on any of them.

### When one payment per call is too much

A Solana transaction costs 5,000 lamports for each signature. A payment signed by the buyer and by a fee payer has two, so 10,000 lamports. For 10,000 calls that adds up to 0.1 SOL in fees alone, plus the wait for each one to land.

Prepaid vouchers get rid of most of that. The buyer deposits once, and then signs a running total:

```
  deposit  $5.00
  call 1   "I owe $0.001 in total"    sequence 1
  call 2   "I owe $0.002 in total"    sequence 2
  call 3   "I owe $0.003 in total"    sequence 3
```

Only the newest voucher counts, because each one includes all those before it. A copy of an old voucher is worth nothing. A lost voucher does no harm, since the next one covers it. And the total can never pass the money that is there.

Two theorems say exactly that. By `voucher_never_overdraws`, whatever vouchers arrive and in whatever order, the claim never goes down and never passes the deposit. By `voucher_replay_is_noop`, sending the same voucher again changes nothing.

These are MODEL results. They show that the rules are right. They do not show that the running service follows them.

### Who holds the money

With one payment per call, the facilitator never holds the buyer's money. It passes on a transaction that the buyer signed.

Prepaid vouchers are different. In the default mode the deposit goes to an address the facilitator controls, and the buyer trusts it for whatever is not yet spent. The published policy also gives a small amount of credit, a quarter of the deposit window, which puts some risk on the seller's side. So deposit what a task needs, not what a month needs. Moving that deposit into a program with a refund the buyer can trigger is the most useful next step for this part of the stack.

## 4. An agent you can hand a wallet to

An AI model reads text and decides what to do next. Some of that text comes from strangers: a web page, an email, a tool's answer. If a stranger's text can change the agent's mind, it can change what the agent pays for. This is called prompt injection, and no model is immune to it.

So the design starts from a blunt assumption: **the agent will be fooled at some point.** Safety has to hold even then.

```
  +--------------------------------------------------+
  |  Agent: reads, plans, asks                       |   may be wrong
  +--------------------------------------------------+
                        | request
  +--------------------------------------------------+
  |  Policy: limits, allowed sellers, expiry, nonce  |   must be right
  +--------------------------------------------------+
                        | signed transaction
  +--------------------------------------------------+
  |  Chain: balances move, or they don't             |   can't be undone
  +--------------------------------------------------+
```

Everything clever goes in the top layer. Everything that must hold goes in the middle one, which is small, boring and has no language model in it. Five rules belong there.

1. **A budget.** A cap per payment and per period. By `agent_stays_in_budget`, no list of requests, however long or strange, spends more than the cap. The proof never mentions what the agent was told, because the check does not look at it.
2. **A list of who may act.** Each agent has its own key, and the owner can remove it.
3. **An expiry.** Permission that nobody remembers giving should run out by itself.
4. **A nonce.** A counter that goes up with every action, so a signed request works once.
5. **A stop button.** The owner can close everything and take the balance back, without asking the agent.

### Case study: the Son of Anton vault

**MODEL.** Son of Anton is a Solana program for a vault that up to eight agents may trade from. It has rules 2, 4 and 5. For each trade it checks that the caller is on the list, that the nonce is the next one, and that the balance covers the amount. Then it updates its books.

Three theorems cover that bookkeeping, for the source at commit `6739080`.

| Theorem | In plain words |
|---------|----------------|
| `only_agents_trade` | A trade goes through only for an agent on the list |
| `trade_cannot_be_replayed` | Once a nonce is used, nothing else signed for it goes through |
| `trade_books_balance` | What leaves the balance is exactly what is added to the volume |

Now the limits, because they matter just as much:

- The program does not trade yet. The call to an exchange is a comment in the source. It keeps books and moves nothing to a market.
- It has no spending cap and no expiry. An agent on the list can spend the whole balance in one call. Rules 1 and 3 are the next things to add.
- The proofs are about a model of the bookkeeping, not about the compiled program.

### Case study: permission that runs out

**MODEL**, and tested locally. Metaplex, a widely used standard for assets on Solana, lets an agent's owner name a delegate that acts for it. That record has no end date, and selling the agent does not cancel it. The new owner has to know about it and revoke it.

The [agent permit](https://github.com/Solizardking/Crust/blob/main/docs/agent-permit.md) adds both limits. It is a small read-only program that answers one question: may this delegate act for this agent right now? It refuses when the permission has expired, and when the agent has changed owner. Here the proof goes further than a model. An automatic solver compared the compiled program with its rules on all of its 21 paths, for every input. It is a tested demo, and no real agent uses it yet.

## 5. Proof, and what it is worth

Testing tries some inputs. A proof covers all of them. For a program that holds money and cannot be recalled, that difference is worth paying for.

### How a proof is made here

Anton is the tool that runs this. It takes a project through five steps.

1. **Say it in plain words.** A file called `SPEC.md` lists the rules: "no trade spends more than the daily limit".
2. **Write the model.** The program's rules are restated in Lean, a language for exact statements and proofs. Each rule in the list gets a theorem with the same name.
3. **A person approves both.** This is the step that cannot be automated. If the rule is wrong, a perfect proof of it is worthless.
4. **A prover fills in the proofs.** An AI model proposes steps, and may fail as often as it likes.
5. **The Lean kernel checks the result.** The kernel is a small program that accepts a proof only if every step follows. It does not care who wrote the proof.

Step 5 is why an AI can be trusted with step 4. The AI is a source of guesses. Nothing it says counts until the kernel agrees. That is the same shape as the agent and its policy in section 4: **let the clever part guess, and let a small, strict part decide.**

### What a proof does not cover

Every proof has an edge, and most trouble lives just past it.

| Gap | The question left open |
|-----|------------------------|
| Rule to intention | Did we ask for the right thing? |
| Model to source | Does the program do what the model says? |
| Source to binary | Did the compiler keep the meaning? |
| Binary to network | Is the program on chain the one we checked, and can someone upgrade it? |
| Outside the model | Prices, stolen keys, a chain that stops, people |

So a result in this project says which of these gaps it closes. "Formally verified", without that list, tells a reader very little. When a proof cannot be found, the honest answer is "unresolved", which is not the same as "false".

[Crust](https://crust.trade) is the work on the middle of that table. It is a language whose compiler gives a machine-checkable reason that the Solana program it wrote matches the rules it was given.

## 6. Settlement on Solana

**LIVE.** The first edition planned a new network because agents need fast finality. Since then Solana has become much faster, and that changes the argument.

In October 2026 Solana switched its main network to a new way of agreeing on blocks, called Alpenglow. In the same month, as a separate change, it finished halving the time between blocks.

| | Before | Now |
|---|--------|-----|
| Time to finality | About 12.8 seconds | About 150 milliseconds is the target |
| Time between blocks | 400 ms | 200 ms |
| Validators' votes | Sent as transactions, stored in blocks | Sent directly, combined into certificates |
| Proof of History | Paced the blocks | No longer paces them |

A block is final after one round of votes if validators with 80% of the stake sign it, or after two rounds with 60% each. The design keeps working with up to 20% of the stake attacking and another 20% offline.

For an agent, 150 milliseconds is less time than most model calls take. A seller can wait for real finality before it does the work, instead of taking a risk on a payment that might vanish. That was the main reason to build a separate chain, and it is now mostly gone.

## 7. A chain of its own

**TEST** for the network, **DESIGN** for everything else in this section. A test network called [Clawd Chain](https://clawdchain.trade) is running, on the same Alpenglow design as Solana. Its coin has no monetary value and its own page says so.

A main network would need a reason that Solana does not already cover. There are three candidates: rules for agents built into the protocol, signatures that survive quantum computers, and private payments by default. All three can be tried as programs on Solana first, and that is the better order. A chain should come last, when programs have shown what they cannot do.

### Trident, corrected

The first edition called its consensus Trident, for its three parts. The idea needs three repairs before it would be safe to build.

**Finality needs more than two thirds, not one third.** The first edition said 33% of the stake was enough to make a block final. It is not. Two separate groups of 33% can each approve a different block, and the chain splits with nobody having broken a rule. Theorem `one_third_is_not_enough` gives that example. With more than two thirds the split cannot happen quietly. By `two_thirds_overlap`, any two final decisions share more than a third of the stake, so more than a third must have signed both. That is provable, and those validators lose their stake.

**Work must stay out of the path to finality.** Proof of work takes a random amount of time. A block cannot be final in under a second if it has to wait for a puzzle that aims at 20 seconds. If work is kept at all, its only job is to hand out new coins.

**One offence, one penalty.** The first edition punished "double signing" with 5% and "equivocation" with 100%. Those are two names for the same act.

| Part | First edition | This edition |
|------|---------------|--------------|
| Ordering | A clock made of repeated hashing | The leader's schedule and vote certificates, as in Alpenglow |
| Finality | 33% of the stake | More than two thirds, or Alpenglow's two-path rule |
| Proof of work | Inside the path to finality | Outside it, and only if new coins are issued |
| Signing two blocks | 5% and also 100% | One offence, one penalty, set before launch |

Alpenglow's own thresholds are lower than two thirds in the two-round case, and safe for a different reason: it assumes less than 20% of the stake is attacking. A design has to pick one set of assumptions and keep to it.

### Is proof of work fair?

The first edition said that memory-hard work gives everyone equal access. The record says otherwise. Special machines were built for Zcash's memory-hard puzzle within a few years of its launch. Work rewards those with cheap power and early hardware.

It also cannot be called energy efficient. "Cognitive work", where useful AI computing replaces the puzzle, sounds better, but nobody knows how to make it cheap to check, hard to fake and impossible to prepare in advance, all at once. Until that is solved, it does not belong in a protocol that holds value.

## 8. Money for a new chain

**DESIGN.** This section is about coins that do not exist. It does not describe the token in section 2.

### The first edition's numbers

The first edition promised 21 billion coins and gave a table for issuing them. The table does not get there.

| Years | Issued each year | Total at the end |
|-------|------------------|------------------|
| 1 to 4 | 2,100,000,000 | 8,400,000,000 |
| 5 to 8 | 1,050,000,000 | 12,600,000,000 |
| 9 to 12 | 525,000,000 | 14,700,000,000 |
| 13 on | 0 | 14,700,000,000 |

It stops 6.3 billion short, which is theorem `first_edition_falls_short`. The block reward pointed the other way. At 1,050 coins per block and a block every 400 ms, the first year alone would have issued about 82.8 billion.

### Two honest ways to do it

**Option A: no new coins.** The live token moves to the new chain through a bridge, one for one. Each token on the new chain is matched by one locked on Solana, and the supply stays at 772.7 million or less. Holders keep what they have. The difficulty is paying for security, because fees must cover the validators from the first day.

**Option B: a new coin with a real cap.** Start at 2.625 billion in the first year and halve every four years.

| Years | Issued each year | Total at the end | Share of the cap |
|-------|------------------|------------------|------------------|
| 1 to 4 | 2,625,000,000 | 10,500,000,000 | 50.0% |
| 5 to 8 | 1,312,500,000 | 15,750,000,000 | 75.0% |
| 9 to 12 | 656,250,000 | 18,375,000,000 | 87.5% |
| 13 to 16 | 328,125,000 | 19,687,500,000 | 93.8% |

This one works for ever. Theorem `halving_stays_under_cap` says that however long it runs, it never passes 21 billion. At 200 ms per block, the first year pays about 16.6 coins per block.

Option B creates a second asset. **There is no plan, promise or rate for swapping the live token into it.** Anyone who buys the live token because of a 21 billion figure is reading about a different thing. For that reason Option A is the simpler and fairer place to start.

### Paying for security

A chain is about as safe as the cost of buying enough stake to attack it. New coins pay for that at first, and fees have to pay for it later. A small chain with little stake is cheap to attack however good its code is. This is the strongest argument for staying on Solana, where that cost is shared with everybody else.

## 9. Privacy

An agent's payments show its strategy. Whoever can see which data it buys, and when, can guess its next move and act first. So privacy here is about not being copied or front-run, as well as about people.

There are three layers, at three very different stages.

| Layer | What it hides | State |
|-------|---------------|-------|
| Private payments | Amounts, and who paid whom | TEST: [Dark Payments](https://percolator.musebook.trade) is on devnet, unaudited, with nothing on mainnet |
| Private reputation | A history, while proving a fact about it | DESIGN |
| Private programs | The strategy itself, while it runs | DESIGN |

Computing on encrypted data (known as FHE) would give the third layer. It is still far slower than ordinary computing, and it does not fit inside a normal Solana transaction. It is a direction to research and not a feature.

Privacy also has an owner's side. Someone who runs an agent needs to see what it did. The design uses a viewing key: outsiders see nothing, and the owner, or an auditor the owner picks, can read everything.

### Keys that outlast quantum computers

A large enough quantum computer could forge the signatures Solana uses today. None exists yet, but a balance that has to be safe for decades needs a plan now.

**LIVE.** A small program on Solana's main network, at `4Qsunqiug2kSojoMWPPtnfShe7U3M3KiWmnBWPBrDkig`, lets a wallet record a commitment to its future quantum-safe keys, so that the link between the two exists before it is needed. It stores that commitment and nothing more. It does not check quantum-safe signatures, it has not been audited, and it does not protect any funds today.

## 10. Who decides

Today this is a small project with one main builder, and that person makes the decisions. The live token cannot be changed by anyone, which is the strongest form of governance it has: none. The services around it can be changed or switched off by those who run them.

A vote of token holders is DESIGN, and the first edition's plan had a flaw. It wanted votes that count by the square root of the holding, so that large holders matter less. With anonymous wallets that is easy to beat. Split 10,000 tokens over 100 wallets, and 100 votes become 1,000. The method needs proof that each voter is one person, which brings back the identity checks it was meant to avoid.

A more modest start would work better:

1. Publish which keys control what, and move them to shared control by several people.
2. Put a delay on every upgrade, so that users can leave before it takes effect.
3. Let holders vote on spending first, where a bad vote costs some money and not the whole system.
4. Never let a vote touch balances.

## 11. Limits and open questions

These are the problems this paper does not solve.

- **The project's own holdings are not listed here.** Readers should be able to see which wallets belong to the project and what they hold.
- **The services are not covered by the proofs.** The voucher and budget theorems are about rules. Tying them to the running code is still to be done.
- **No independent audit.** Nothing described here has been audited by an outside firm for this edition.
- **Prepaid deposits need trust.** See section 3. A program with a refund would fix it.
- **Finality is a target.** 150 ms is what Solana expects, not a guarantee, and a network can stop.
- **Buying the right thing.** A payment proves that money moved. It does not prove that the data was true or the work was good. Reputation, escrow and refunds help, and none of them settles it.
- **The law.** Who is responsible when an agent signs a contract, and which rules apply to it, depends on the country and is changing.

### What could go wrong

| Attack | What stops it | What is left |
|--------|---------------|--------------|
| A web page tells the agent to pay a stranger | Budget and list of allowed sellers | Losses up to the budget |
| The agent's key is stolen | Owner removes the key, permission expires | Losses until then, up to the budget |
| A signed payment is sent twice | Nonce, or a running total | None in the model |
| A fake token with a familiar name | Matching the full address | An agent that only reads names |
| The seller takes the money and does nothing | Small payments, reputation | One payment |
| The facilitator goes offline | Pay per call through another one | Prepaid deposits are stuck until it returns |
| A bug in the policy program | Proofs, tests, upgrade delay | The gaps in section 5 |

## 12. Roadmap

There are no dates here, because a date would be a guess. The order matters more: each step makes the next one safer.

### Done

- [x] $CLAWD on Solana, with no mint or freeze authority
- [x] x402 facilitator answering for Solana mainnet
- [x] Prepaid vouchers
- [x] Lean models for the vault, the budget and the vouchers
- [x] Commitments to quantum-safe keys, on mainnet
- [x] Clawd Chain test network

### Next

- [ ] A spending cap and an expiry in the Son of Anton vault, then a real exchange call
- [ ] A voucher deposit held by a program, with a refund the buyer can trigger
- [ ] A list of the project's wallets, and who controls each program
- [ ] An outside audit of whatever holds money
- [ ] Proofs that cover the compiled programs, not only their models

### Later, if the steps above show a need

- [ ] Private payments on mainnet, after an audit
- [ ] Holder votes on spending
- [ ] A main network, starting from Option A

## 13. How it compares

Four different kinds of thing are often put in one table, as if they competed. They do not. This table shows which job each one does.

| | Bitcoin | Ethereum | Solana | This project |
|---|---------|----------|--------|--------------|
| What it is | A currency | A network for programs | A network for programs | A token and tools on Solana |
| Supply rule | Capped at 21 million | No cap | No cap | No new tokens can be made |
| Finality | About an hour by custom | About 15 minutes | About 150 ms, targeted | Solana's |
| Who keeps it safe | Miners | Validators | Validators | Solana's validators |
| Made for agents | No | No | No | Yes: limits, permissions, proofs |

The safety, the speed and the uptime come from Solana. What this project adds is the part in the last row.

## Conclusion

Machines are going to spend money. The interesting question is not how fast they can do it. It is how you let something spend on your behalf when you cannot watch it, and when it will sometimes be wrong.

Our answer has three parts. Pay in small steps, so that each mistake is small. Put the limits in code that does not listen to arguments. Prove that code, and be exact about what the proof leaves out.

Sound money is part of that. A supply that nobody can raise is a rule that does not listen to arguments either.

---

*"In the depths of the 8 bit waters, a new currency rises. Not for banks, not for governments, but for the agents, robots, and humans who will build the future."*

— clawdbot 🦈💊

---

## Appendix A: The theorems

All thirteen are in [one file](/reference/clawd-paper.lean). With Lean 4.36.0 installed, run `lean clawd-paper.lean`. No output means that every proof was accepted. No step is assumed or skipped, and nothing is used beyond Lean's three standard axioms.

| Theorem | Section | What it says |
|---------|---------|--------------|
| `supply_never_grows` | 2 | Without a mint authority, supply only stays or falls |
| `authority_means_no_cap` | 2 | With one, there is no limit |
| `voucher_never_overdraws` | 3 | Vouchers never claim more than the deposit |
| `voucher_replay_is_noop` | 3 | A repeated voucher does nothing |
| `agent_stays_in_budget` | 4 | No list of requests passes the cap |
| `only_agents_trade` | 4 | Only listed agents can trade |
| `trade_cannot_be_replayed` | 4 | Each nonce works once |
| `trade_books_balance` | 4 | The vault's books add up |
| `two_thirds_overlap` | 7 | Conflicting final blocks need a provable double vote |
| `one_third_is_not_enough` | 7 | With a third, a split needs no double vote |
| `first_edition_falls_short` | 8 | The old table stops at 14.7 billion |
| `halving_has_a_limit` | 8 | Halving issues at most eight times the first year |
| `halving_stays_under_cap` | 8 | The new table never passes 21 billion |

They are about small models of the ideas in this paper. None of them is about a price, a deployed program or a network that has not been built.

## Appendix B: What changed since the first edition

| First edition said | This edition says | Why |
|--------------------|-------------------|-----|
| 21 billion supply, 12 decimals | 772.7 million, 6 decimals | That is what is on chain |
| 70% mining, 20% staking, 10% fund | None of these exist | The live token cannot be minted |
| 4 to 8% a year for staking | Removed | There is no staking and no yield |
| 21 billion issued over 12 years | 14.7 billion by its own table | Added up, and proved |
| 33% of stake for finality | More than two thirds | A third allows a silent split |
| 100% uptime | Removed | No network can promise that |
| Bitcoin-like, private and energy efficient, already | Marked TEST or DESIGN | Not built |
| 493 API routes, with a table of them | Removed | We could not confirm the number. The public description at x402.wtf lists 8 paths |
| Payments in USDC on Base | USDC on Solana first, others by state | Matches the service |
| `x-payment` headers | `PAYMENT-REQUIRED`, `PAYMENT-SIGNATURE`, `PAYMENT-RESPONSE` | Version 2 of x402 |

## References

1. [x402 specification, version 2](https://github.com/x402-foundation/x402/blob/main/specs/x402-specification-v2.md)
2. [Alpenglow on Solana](https://solana.com/upgrades/alpenglow)
3. [Agent payments with x402 on Solana](https://solana.com/docs/payments/agentic-payments/x402)
4. [x402.wtf service guide](https://x402.wtf/SKILL.md)
5. [Agent permit, with its tests and proofs](https://github.com/Solizardking/Crust/blob/main/docs/agent-permit.md)
6. [Clawd Chain explorer](https://clawdchain.trade)
7. [Lean](https://lean-lang.org)

*This paper describes technology. It is not an offer, a promise or financial advice. Tokens like $CLAWD are high risk, and you can lose everything you put in.*
