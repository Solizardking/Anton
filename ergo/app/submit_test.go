package app_test

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"

	"ergo.services/ergo/gen"
	"ergo.services/ergo/testing/stage"

	"github.com/Solizardking/aristotle-agent/ergo/actors"
	"github.com/Solizardking/aristotle-agent/ergo/app"
	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
	"github.com/Solizardking/aristotle-agent/ergo/verdict"
)

type fakeBackend struct {
	mu       sync.Mutex
	prepares int
	submits  int
	answers  int
	codegens int
	status   string
	billing  bool
	question *messages.Question
}

func (f *fakeBackend) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	w.Header().Set("Content-Type", "application/json")
	switch r.Method + " " + r.URL.Path {
	case "POST /api/codegen":
		f.codegens++
		io.WriteString(w, `{"id":"bundle-1","name":"risk_vault","kind":"rust"}`)
	case "POST /api/runs/submit/prepare":
		f.prepares++
		io.WriteString(w, `{"confirmation_token":"btok","expires_in_seconds":600}`)
	case "POST /api/runs/submit":
		f.submits++
		var body map[string]any
		json.NewDecoder(r.Body).Decode(&body)
		if body["confirmation_token"] != "btok" {
			http.Error(w, `{"detail":"bad token"}`, http.StatusConflict)
			return
		}
		io.WriteString(w, `{"project_id":"mock-0001","task_id":"t1","record_id":"rec-1"}`)
	case "GET /api/projects/mock-0001":
		status := f.status
		if status == "" {
			status = "COMPLETE"
		}
		qs := []any{}
		if f.question != nil {
			qs = append(qs, map[string]any{
				"question_id": f.question.QuestionID, "content": f.question.Content,
				"suggestions": f.question.Suggestions, "state": f.question.State,
			})
		}
		json.NewEncoder(w).Encode(map[string]any{
			"run":          map[string]any{"status": status, "label": label(status), "has_verdict": status == "COMPLETE" && !f.billing},
			"properties":   []map[string]any{{"name": "no_panic", "status": "PROVED"}},
			"questions":    qs,
			"billing_stop": f.billing || status == "OUT_OF_BUDGET",
			"summary":      map[string]any{"overall": status},
		})
	case "GET /api/projects/mock-0001/fix-prompt":
		io.WriteString(w, `{"fix_prompt":"propose a fix without applying it","note":"proposal only; nothing was sent","refuted":["trade_cap"]}`)
	default:
		if strings.HasSuffix(r.URL.Path, "/answer") && r.Method == http.MethodPost {
			f.answers++
			io.WriteString(w, `{"state":"ANSWERED"}`)
			return
		}
		http.NotFound(w, r)
	}
}

func label(status string) string {
	if status == "OUT_OF_BUDGET" {
		return verdict.NoVerdictLabel
	}
	return status
}

func start(t *testing.T, cfg config.Config, f *fakeBackend) (*stage.Node, *fakeBackend) {
	t.Helper()
	if f == nil {
		f = &fakeBackend{}
	}
	srv := httptest.NewServer(f)
	t.Cleanup(srv.Close)
	cfg.BackendURL = srv.URL
	if cfg.Mode == "" && cfg.DefaultCapCredits == 0 {
		cfg = config.Default()
		cfg.BackendURL = srv.URL
	}
	if cfg.DefaultCapCredits == 0 {
		def := config.Default()
		if cfg.Mode == "" {
			cfg.Mode = def.Mode
		}
		cfg.DefaultCapCredits = def.DefaultCapCredits
		cfg.MaxCapCredits = def.MaxCapCredits
		cfg.BackendURL = srv.URL
	}
	s := stage.New(t)
	n := s.StartNode("aristotle", stage.NodeOptions{
		Applications: []gen.ApplicationBehavior{app.New(cfg)},
		Mode:         gen.NetworkModeDisabled,
	})
	return n, f
}

func intent(cap int) messages.Intent {
	return messages.Intent{
		Action:     messages.ActionSubmit,
		ProjectID:  "proj-demo",
		CapCredits: cap,
		Name:       "demo",
		Prompt:     "verify SPEC.md",
		BundleHash: "hash1",
		BundleID:   "bundle-1",
	}
}

func TestNoSubmitWithoutToken(t *testing.T) {
	n, f := start(t, config.Default(), nil)
	resp, err := n.Call(actors.NameVerifier, messages.Submit{Intent: intent(300)})
	if err != nil {
		t.Fatal(err)
	}
	got := resp.(messages.SubmitResult)
	if got.OK {
		t.Fatal("submit without a token must be refused")
	}
	if !strings.Contains(strings.ToLower(got.Reason), "token") {
		t.Fatalf("reason should mention the token, got %q", got.Reason)
	}
	if f.submits != 0 || f.prepares != 0 {
		t.Fatalf("backend must not be called without a Go token: prepares=%d submits=%d", f.prepares, f.submits)
	}
}

func TestSubmitTokenIsSingleUseAndMockDefault(t *testing.T) {
	n, f := start(t, config.Default(), nil)
	in := intent(300)

	issued, err := n.Call(actors.NameProjectGate, messages.IssueToken{Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	tok := issued.(messages.IssueTokenResult)
	if !tok.OK || tok.Token == "" {
		t.Fatalf("issue: %#v", issued)
	}

	first, err := n.Call(actors.NameVerifier, messages.Submit{Token: tok.Token, Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	got := first.(messages.SubmitResult)
	if !got.OK {
		t.Fatalf("authorized mock submit failed: %#v", got)
	}
	if got.Mode != string(config.ModeMock) {
		t.Fatalf("mock must be the default mode, got %q", got.Mode)
	}
	if got.ProjectID != "mock-0001" || got.RecordID != "rec-1" || f.submits != 1 {
		t.Fatalf("expected FastAPI submit: %#v prepares=%d submits=%d", got, f.prepares, f.submits)
	}

	second, err := n.Call(actors.NameVerifier, messages.Submit{Token: tok.Token, Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	if second.(messages.SubmitResult).OK {
		t.Fatal("token must be single-use; second submit must fail")
	}
	if f.submits != 1 {
		t.Fatalf("second attempt must not submit again, got %d", f.submits)
	}
}

func TestOverCapRefusedEvenWithToken(t *testing.T) {
	n, f := start(t, config.Default(), nil)
	in := intent(5001)
	issued, err := n.Call(actors.NameProjectGate, messages.IssueToken{Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	tok := issued.(messages.IssueTokenResult).Token
	resp, err := n.Call(actors.NameVerifier, messages.Submit{Token: tok, Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	got := resp.(messages.SubmitResult)
	if got.OK {
		t.Fatal("over-cap submit must be refused")
	}
	if !strings.Contains(got.Reason, "ARISTOTLE_MAX_CAP_CREDITS") && !strings.Contains(got.Reason, "exceed") {
		t.Fatalf("reason should mention the cap, got %q", got.Reason)
	}
	if f.submits != 0 || f.prepares != 0 {
		t.Fatal("over-cap must not reach the backend")
	}
}

func TestReporterOutOfBudgetIsNotAVerdict(t *testing.T) {
	n, _ := start(t, config.Default(), nil)
	resp, err := n.Call(actors.NameReporter, messages.Classify{
		TaskStatus: "OUT_OF_BUDGET",
		Properties: []messages.Property{{Name: "trade_cap", Status: "PROVED"}},
	})
	if err != nil {
		t.Fatal(err)
	}
	got := resp.(messages.ClassifyResult)
	if got.HasVerdict || got.Overall != verdict.NoVerdictLabel {
		t.Fatalf("OUT_OF_BUDGET must not be a verdict: %+v", got)
	}
	if got.Properties[0].Status != "PROVED" {
		t.Fatalf("property status rewritten: %+v", got.Properties[0])
	}
}

func TestDefaultConfigIsMock(t *testing.T) {
	n, _ := start(t, config.Config{}, nil)
	info, err := n.Native().Inspect(mustPID(t, n, actors.NameVerifier))
	if err != nil {
		t.Fatal(err)
	}
	if info["mode"] != string(config.ModeMock) {
		t.Fatalf("inspect mode: %#v", info)
	}
	if strings.Contains(strings.Join(values(info), ","), "sk-") {
		t.Fatal("inspect must not leak key material")
	}
}

func TestQuestionsAreSurfacedAndNeverAnswered(t *testing.T) {
	f := &fakeBackend{status: "IN_PROGRESS", question: &messages.Question{
		QuestionID: "mock-q-1",
		Content:    "MOCK QUESTION: Should `now` be treated as non-decreasing?",
		State:      "PENDING",
	}}
	n, f := start(t, config.Default(), f)
	in := intent(300)
	tok, err := n.Call(actors.NameProjectGate, messages.IssueToken{Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	resp, err := n.Call(actors.NameVerifier, messages.Submit{Token: tok.(messages.IssueTokenResult).Token, Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	got := resp.(messages.SubmitResult)
	if !got.OK || len(got.Questions) != 1 {
		t.Fatalf("expected surfaced question: %#v", got)
	}
	if !strings.Contains(got.Questions[0].Content, "MOCK QUESTION") {
		t.Fatalf("question must be verbatim: %#v", got.Questions[0])
	}
	if f.answers != 0 {
		t.Fatal("Ergo must never auto-answer Aristotle questions")
	}
}

func TestCancelAtCapReportedAsBillingStop(t *testing.T) {
	f := &fakeBackend{status: "OUT_OF_BUDGET", billing: true}
	n, _ := start(t, config.Default(), f)
	in := intent(300)
	tok, err := n.Call(actors.NameProjectGate, messages.IssueToken{Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	resp, err := n.Call(actors.NameVerifier, messages.Submit{Token: tok.(messages.IssueTokenResult).Token, Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	got := resp.(messages.SubmitResult)
	if !got.OK || !got.BillingStop || got.HasVerdict || got.TaskStatus != "OUT_OF_BUDGET" {
		t.Fatalf("expected billing stop: %#v", got)
	}
}

func TestGeneratorUsesBackend(t *testing.T) {
	n, f := start(t, config.Default(), nil)
	resp, err := n.Call(actors.NameGenerator, messages.GenerateVault{Name: "risk_vault"})
	if err != nil {
		t.Fatal(err)
	}
	got := resp.(messages.GenerateVaultResult)
	if !got.OK || got.BundleID != "bundle-1" || f.codegens != 1 {
		t.Fatalf("codegen via backend: %#v calls=%d", got, f.codegens)
	}
}

func mustPID(t *testing.T, n *stage.Node, name gen.Atom) gen.PID {
	t.Helper()
	pid, err := n.ProcessPID(name)
	if err != nil {
		t.Fatal(err)
	}
	return pid
}

func values(m map[string]string) []string {
	out := make([]string, 0, len(m))
	for _, v := range m {
		out = append(out, v)
	}
	return out
}
