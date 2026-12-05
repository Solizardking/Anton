package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/messages"
	"github.com/Solizardking/aristotle-agent/ergo/verdict"
)

type Reporter struct {
	act.Actor
}

func FactoryReporter() gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &Reporter{} }
}

func (a *Reporter) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.Classify:
		return verdict.Summarize(req.TaskStatus, req.Properties), nil
	default:
		return messages.ClassifyResult{Overall: fmt.Sprintf("unknown request %T", request)}, nil
	}
}
