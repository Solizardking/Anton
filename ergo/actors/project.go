package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/messages"
	"github.com/Solizardking/aristotle-agent/ergo/project"
)

type ProjectGate struct {
	act.Actor
	gate *project.Gate
}

func FactoryProjectGate(gate *project.Gate) gen.ProcessFactory {
	return func() gen.ProcessBehavior {
		return &ProjectGate{gate: gate}
	}
}

func (a *ProjectGate) Init(args ...any) error {
	if a.gate == nil {
		a.gate = project.New(configFromArgs(args))
	}
	return nil
}

func (a *ProjectGate) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.IssueToken:
		tok, ttl, err := a.gate.Issue(req.Intent)
		if err != nil {
			return messages.IssueTokenResult{Reason: err.Error()}, nil
		}
		return messages.IssueTokenResult{OK: true, Token: tok, TTLSeconds: int(ttl.Seconds())}, nil
	case messages.ConsumeToken:
		if err := a.gate.Consume(req.Token, req.Intent); err != nil {
			return messages.ConsumeTokenResult{Reason: err.Error()}, nil
		}
		return messages.ConsumeTokenResult{OK: true}, nil
	default:
		return messages.ConsumeTokenResult{Reason: fmt.Sprintf("unknown request %T", request)}, nil
	}
}
