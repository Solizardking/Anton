package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/backend"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

// FixLoop fetches a propose-only fix prompt from FastAPI. It never continues
// a billed run and never applies a fix.
type FixLoop struct {
	act.Actor
	client *backend.Client
}

func FactoryFixLoop(client *backend.Client) gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &FixLoop{client: client} }
}

func (a *FixLoop) Init(args ...any) error {
	if a.client == nil {
		a.client = backend.New(configFromArgs(args).BackendURL)
	}
	return nil
}

func (a *FixLoop) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.ProposeFix:
		if req.ProjectID != "" && a.client != nil {
			fp, err := a.client.FixPrompt(req.ProjectID)
			if err != nil {
				return messages.ProposeFixResult{Reason: err.Error(), Apply: false}, nil
			}
			return messages.ProposeFixResult{OK: true, Prompt: fp.FixPrompt, Apply: false, Reason: fp.Note}, nil
		}
		names := ""
		for i, n := range req.Refuted {
			if i > 0 {
				names += ", "
			}
			names += n
		}
		if names == "" {
			names = "the refuted properties"
		}
		prompt := fmt.Sprintf("%s were refuted. Propose a minimal fix to src/lib.rs for each, without applying it, and explain which requirement each change restores.", names)
		return messages.ProposeFixResult{OK: true, Prompt: prompt, Apply: false}, nil
	default:
		return messages.ProposeFixResult{Reason: fmt.Sprintf("unknown request %T", request)}, nil
	}
}
