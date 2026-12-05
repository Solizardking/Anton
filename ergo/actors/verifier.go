package actors

import (
	"fmt"

	"ergo.services/ergo/act"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/backend"
	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
	"github.com/Solizardking/aristotle-agent/ergo/verdict"
)

// Verifier consults ProjectGate and CreditGate, then submits only through
// this repo's FastAPI backend (prepare + confirm token + submit). It never
// calls Aristotle, aristotlelib, or Anthropic, and it never answers questions.
type Verifier struct {
	act.Actor
	cfg    config.Config
	client *backend.Client
}

func FactoryVerifier(cfg config.Config, client *backend.Client) gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &Verifier{cfg: cfg, client: client} }
}

func (a *Verifier) Init(args ...any) error {
	a.cfg = configFromArgs(append([]any{a.cfg}, args...))
	if a.cfg.Mode == "" {
		a.cfg = config.Default()
	}
	if a.client == nil {
		a.client = backend.New(a.cfg.BackendURL)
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
		Requested:        req.Intent.CapCredits,
		AdditionalSpend:  requestedOrDefault(req.Intent.CapCredits, a.cfg.DefaultCapCredits),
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

	if req.Intent.BundleID == "" {
		return messages.SubmitResult{Reason: "bundle_id is required; call generator (POST /api/codegen) first"}, nil
	}
	if a.client == nil {
		return messages.SubmitResult{Reason: "backend client is not configured"}, nil
	}

	prompt := req.Intent.Prompt
	payload := backend.SubmitPayload{
		BundleID:    req.Intent.BundleID,
		Name:        requestedName(req.Intent.Name),
		Scope:       "supplied_code_only",
		CapCredits:  float64(capRes.Cap),
		CancelAtCap: true,
		Questions:   true,
	}
	if prompt != "" {
		payload.Prompt = &prompt
	}

	prep, err := a.client.PrepareSubmit(payload)
	if err != nil {
		return messages.SubmitResult{Reason: "backend prepare: " + err.Error()}, nil
	}
	if prep.ConfirmationToken == "" {
		return messages.SubmitResult{Reason: "backend prepare returned no confirmation token"}, nil
	}
	sub, err := a.client.Submit(payload, prep.ConfirmationToken)
	if err != nil {
		return messages.SubmitResult{Reason: "backend submit: " + err.Error()}, nil
	}

	detail, err := a.client.Project(sub.ProjectID)
	if err != nil {
		return messages.SubmitResult{
			OK:        true,
			Mode:      string(a.cfg.Mode),
			ProjectID: sub.ProjectID,
			RecordID:  sub.RecordID,
			Reason:    "submitted via FastAPI; status read failed: " + err.Error(),
		}, nil
	}

	props := make([]messages.Property, 0, len(detail.Properties))
	for _, p := range detail.Properties {
		props = append(props, messages.Property{Name: p.Name, Status: p.Status})
	}
	qs := make([]messages.Question, 0, len(detail.Questions))
	for _, q := range detail.Questions {
		qs = append(qs, messages.Question{
			QuestionID:  q.QuestionID,
			Content:     q.Content,
			Suggestions: q.Suggestions,
			State:       q.State,
		})
	}

	status := detail.Run.Status
	billing := detail.BillingStop || status == "OUT_OF_BUDGET"
	if billing {
		status = "OUT_OF_BUDGET"
	}
	tv := verdict.ClassifyTask(status)
	reason := "submitted via FastAPI /api/runs/submit"
	if billing {
		reason = "canceled at cap; OUT_OF_BUDGET is a billing stop, not a verification verdict"
	} else if len(qs) > 0 {
		reason = "Aristotle asked a question; surfaced verbatim and not answered"
	}

	return messages.SubmitResult{
		OK:          true,
		Mode:        string(a.cfg.Mode),
		TaskStatus:  status,
		ProjectID:   sub.ProjectID,
		RecordID:    sub.RecordID,
		BillingStop: billing,
		HasVerdict:  tv.HasVerdict && !billing,
		Label:       tv.Label,
		Properties:  props,
		Questions:   qs,
		Reason:      reason,
	}, nil
}

func requestedOrDefault(requested, fallback int) int {
	if requested == 0 {
		return fallback
	}
	return requested
}

func requestedName(name string) string {
	if name == "" {
		return "clawd/ergo"
	}
	return name
}

func (a *Verifier) HandleInspect(from gen.PID, item ...string) map[string]string {
	url := ""
	if a.client != nil {
		url = a.client.BaseURL
	}
	return map[string]string{
		"mode":                     string(a.cfg.Mode),
		"backend_url":              url,
		"aristotle_key_configured": fmt.Sprintf("%t", a.cfg.AristotleKeyConfigured),
		"anthropic_key_configured": fmt.Sprintf("%t", a.cfg.AnthropicKeyConfigured),
	}
}
