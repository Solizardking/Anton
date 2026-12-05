package app_test

import (
	"strings"
	"testing"

	"ergo.services/ergo/gen"
	"ergo.services/ergo/testing/stage"

	"github.com/Solizardking/aristotle-agent/ergo/actors"
	"github.com/Solizardking/aristotle-agent/ergo/app"
	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
	"github.com/Solizardking/aristotle-agent/ergo/verdict"
)

func start(t *testing.T, cfg config.Config) *stage.Node {
	t.Helper()
	s := stage.New(t)
	return s.StartNode("aristotle", stage.NodeOptions{
		Applications: []gen.ApplicationBehavior{app.New(cfg)},
		Mode:         gen.NetworkModeDisabled,
	})
}

func intent(cap int) messages.Intent {
	return messages.Intent{
		Action:     messages.ActionSubmit,
		ProjectID:  "proj-demo",
		CapCredits: cap,
		Name:       "demo",
		Prompt:     "verify SPEC.md",
		BundleHash: "hash1",
	}
}

func TestNoSubmitWithoutToken(t *testing.T) {
	n := start(t, config.Default())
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
}

func TestSubmitTokenIsSingleUseAndMockDefault(t *testing.T) {
	n := start(t, config.Default())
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

	second, err := n.Call(actors.NameVerifier, messages.Submit{Token: tok.Token, Intent: in})
	if err != nil {
		t.Fatal(err)
	}
	if second.(messages.SubmitResult).OK {
		t.Fatal("token must be single-use; second submit must fail")
	}
}

func TestOverCapRefusedEvenWithToken(t *testing.T) {
	n := start(t, config.Default())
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
}

func TestReporterOutOfBudgetIsNotAVerdict(t *testing.T) {
	n := start(t, config.Default())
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
	n := start(t, config.Config{}) // empty Mode must default to mock via app.New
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
