package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/credit"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

type CreditGate struct {
	act.Actor
	gate *credit.Gate
}

func FactoryCreditGate(gate *credit.Gate) gen.ProcessFactory {
	return func() gen.ProcessBehavior {
		return &CreditGate{gate: gate}
	}
}

func (a *CreditGate) Init(args ...any) error {
	if a.gate == nil {
		a.gate = credit.New(configFromArgs(args))
	}
	return nil
}

func (a *CreditGate) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.CheckCap:
		cap, err := a.gate.ApproveCap(req.Requested)
		if err != nil {
			return messages.CheckCapResult{Reason: err.Error()}, nil
		}
		additional := req.AdditionalSpend
		if additional == 0 && req.AlreadySpent == 0 {
			// A cap check with no debit still approves the cap.
			return messages.CheckCapResult{OK: true, Cap: cap}, nil
		}
		if err := a.gate.AllowSpend(cap, req.AlreadySpent, additional); err != nil {
			return messages.CheckCapResult{Cap: cap, Reason: err.Error()}, nil
		}
		return messages.CheckCapResult{OK: true, Cap: cap}, nil
	default:
		return messages.CheckCapResult{Reason: fmt.Sprintf("unknown request %T", request)}, nil
	}
}

func (a *CreditGate) HandleInspect(from gen.PID, item ...string) map[string]string {
	return map[string]string{
		"default_cap": fmt.Sprintf("%d", a.gate.DefaultCap()),
		"max_cap":     fmt.Sprintf("%d", a.gate.MaxCap()),
	}
}

func configFromArgs(args []any) config.Config {
	for _, a := range args {
		if c, ok := a.(config.Config); ok {
			return c
		}
		if c, ok := a.(*config.Config); ok && c != nil {
			return *c
		}
	}
	return config.Default()
}
