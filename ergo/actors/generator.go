package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

// Generator is a stub for this slice. It describes a mock-mode
// `clawd-aristotle gen vault` command and does not exec billed verify.
type Generator struct {
	act.Actor
}

func FactoryGenerator() gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &Generator{} }
}

func (a *Generator) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.GenerateVault:
		out := req.OutDir
		if out == "" {
			out = "./out/risk_vault"
		}
		cmd := []string{"clawd-aristotle", "gen", "vault", out}
		return messages.GenerateVaultResult{
			OK:     true,
			Reason: "stub: would run clawd-aristotle gen vault with ARISTOTLE_MODE=mock (no Aristotle credits)",
			Cmd:    cmd,
		}, nil
	default:
		return messages.GenerateVaultResult{Reason: fmt.Sprintf("unknown request %T", request)}, nil
	}
}
