# anton-ergo

Proves several Anton projects from the command line, for other agents and for batch work. It is a client of the Anton
API, built on [Ergo Framework](https://ergo.services/). The website does not need it.

```bash
export ANTON_URL=https://anton.crust.trade
export ANTON_SERVICE_SECRET=...        # the same value the server has; this account can see every project
go run ./cmd/anton-ergo <project id> [<project id> ...]
```

- It starts a run only when a person has approved the project's rules. It cannot approve them itself.
- It exits with 0 when everything is proved, 1 when something is unresolved, and 2 when a run has no verdict.
- Statuses are printed as the server gave them. Only `PROVED` is a pass.

Test it with `go test ./...`.
