package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/backend"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

// Generator calls this repo's FastAPI POST /api/codegen. It never talks to
// Aristotle or Anthropic itself.
type Generator struct {
	act.Actor
	client *backend.Client
}

func FactoryGenerator(client *backend.Client) gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &Generator{client: client} }
}

func (a *Generator) Init(args ...any) error {
	if a.client == nil {
		a.client = backend.New(configFromArgs(args).BackendURL)
	}
	return nil
}

func (a *Generator) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.GenerateVault:
		name := req.Name
		if name == "" {
			name = "risk_vault"
		}
		if a.client == nil {
			return messages.GenerateVaultResult{Reason: "backend client is not configured"}, nil
		}
		out, err := a.client.Codegen(name)
		if err != nil {
			return messages.GenerateVaultResult{Reason: err.Error()}, nil
		}
		return messages.GenerateVaultResult{
			OK:       true,
			BundleID: out.ID,
			Name:     out.Name,
			Reason:   "created via FastAPI /api/codegen",
		}, nil
	default:
		return messages.GenerateVaultResult{Reason: fmt.Sprintf("unknown request %T", request)}, nil
	}
}
