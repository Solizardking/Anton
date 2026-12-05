package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

// Verifier is a stub submit path: it always consults ProjectGate and
// CreditGate, and in this slice only completes a mock run. Live Aristotle
// submit is refused rather than sent.
type Verifier struct {
	act.Actor
	cfg config.Config
}

func FactoryVerifier(cfg config.Config) gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &Verifier{cfg: cfg} }
}

func (a *Verifier) Init(args ...any) error {
	a.cfg = configFromArgs(append([]any{a.cfg}, args...))
	if a.cfg.Mode == "" {
		a.cfg = config.Default()
	}
	return nil
}

func (a *Verifier) HandleCall(from gen.PID, ref gen.Ref, request any) (any, error) {
	switch req := request.(type) {
	case messages.Submit:
		return a.submit(req)
	default:
		return messages.SubmitResult{Reason: fmt.Sprintf("unknown request %T", request)}, nil
	}
}

func (a *Verifier) submit(req messages.Submit) (messages.SubmitResult, error) {
	if req.Token == "" {
		return messages.SubmitResult{Reason: "confirmation token is required; issue a token and confirm first"}, nil
	}

	consumed, err := a.Call(NameProjectGate, messages.ConsumeToken{Token: req.Token, Intent: req.Intent})
	if err != nil {
		return messages.SubmitResult{Reason: err.Error()}, nil
	}
	cr, ok := consumed.(messages.ConsumeTokenResult)
	if !ok {
		return messages.SubmitResult{Reason: fmt.Sprintf("unexpected consume result %T", consumed)}, nil
	}
	if !cr.OK {
		return messages.SubmitResult{Reason: cr.Reason}, nil
	}

	checked, err := a.Call(NameCreditGate, messages.CheckCap{
		Requested:       req.Intent.CapCredits,
		AdditionalSpend: requestedOrDefault(req.Intent.CapCredits, a.cfg.DefaultCapCredits),
	})
	if err != nil {
		return messages.SubmitResult{Reason: err.Error()}, nil
	}
	capRes, ok := checked.(messages.CheckCapResult)
	if !ok {
		return messages.SubmitResult{Reason: fmt.Sprintf("unexpected cap result %T", checked)}, nil
	}
	if !capRes.OK {
		return messages.SubmitResult{Reason: capRes.Reason}, nil
	}

	if a.cfg.Mode != config.ModeMock {
		return messages.SubmitResult{
			Reason: "live submit is not implemented in this slice; refusing rather than calling Aristotle",
			Mode:   string(a.cfg.Mode),
		}, nil
	}

	return messages.SubmitResult{
		OK:         true,
		Mode:       string(config.ModeMock),
		TaskStatus: "COMPLETE",
		ProjectID:  req.Intent.ProjectID,
		Reason:     "mock run; Aristotle was not contacted",
		Properties: []messages.Property{},
	}, nil
}

func requestedOrDefault(requested, fallback int) int {
	if requested == 0 {
		return fallback
	}
	return requested
}

func (a *Verifier) HandleInspect(from gen.PID, item ...string) map[string]string {
	return map[string]string{
		"mode":                      string(a.cfg.Mode),
		"aristotle_key_configured":  fmt.Sprintf("%t", a.cfg.AristotleKeyConfigured),
		"anthropic_key_configured":  fmt.Sprintf("%t", a.cfg.AnthropicKeyConfigured),
	}
}
