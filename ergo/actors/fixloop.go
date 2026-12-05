package actors

import (
	"fmt"
	"strings"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

// FixLoop is a propose-only stub. It never applies fixes or starts a billed continue.
type FixLoop struct {
	act.Actor
}

func FactoryFixLoop() gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &FixLoop{} }
}

func (a *FixLoop) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.ProposeFix:
		names := strings.Join(req.Refuted, ", ")
		if names == "" {
			names = "the refuted properties"
		}
		prompt := fmt.Sprintf("%s were refuted. Propose a minimal fix to src/lib.rs for each, without applying it, and explain which requirement each change restores.", names)
		return messages.ProposeFixResult{OK: true, Prompt: prompt, Apply: false}, nil
	default:
		return messages.ProposeFixResult{Reason: fmt.Sprintf("unknown request %T", request)}, nil
	}
}
