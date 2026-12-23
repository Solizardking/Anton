# Agent budget

These rules are about `proofs/AgentBudget.lean`, a model of `agent_budget.crust` that a person wrote. They say nothing about the compiled program.

- **R-1 `spent_never_passes_the_limit`**: However many calls are made, and whoever makes them, a budget that starts at or under its limit stays that way.
- **R-2 `a_refused_call_changes_nothing`**: A call that is not allowed leaves the budget exactly as it was.
