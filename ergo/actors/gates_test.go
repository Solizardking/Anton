package actors_test

import (
	"testing"

	"ergo.services/ergo/gen"
	"ergo.services/ergo/testing/check"
	"ergo.services/ergo/testing/unit"

	"github.com/Solizardking/aristotle-agent/ergo/actors"
	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/credit"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
	"github.com/Solizardking/aristotle-agent/ergo/project"
)

func TestCreditGateActorRefusesOverMax(t *testing.T) {
	sub, err := unit.Spawn(t, actors.FactoryCreditGate(credit.New(config.Default())), gen.ProcessOptions{})
	if err != nil {
		t.Fatal(err)
	}
	resp, err := sub.Call(gen.PID{}, messages.CheckCap{Requested: 5001})
	check.NoError(t, err)
	got, ok := resp.(messages.CheckCapResult)
	if !ok || got.OK {
		t.Fatalf("expected a refusal, got %#v", resp)
	}
}

func TestProjectGateActorTokenIsSingleUse(t *testing.T) {
	sub, err := unit.Spawn(t, actors.FactoryProjectGate(project.New(config.Default())), gen.ProcessOptions{})
	if err != nil {
		t.Fatal(err)
	}
	in := messages.Intent{Action: messages.ActionSubmit, ProjectID: "p", CapCredits: 300}
	issued, err := sub.Call(gen.PID{}, messages.IssueToken{Intent: in})
	check.NoError(t, err)
	tok := issued.(messages.IssueTokenResult)
	if !tok.OK || tok.Token == "" {
		t.Fatalf("issue: %#v", issued)
	}
	first, err := sub.Call(gen.PID{}, messages.ConsumeToken{Token: tok.Token, Intent: in})
	check.NoError(t, err)
	if !first.(messages.ConsumeTokenResult).OK {
		t.Fatalf("first consume: %#v", first)
	}
	second, err := sub.Call(gen.PID{}, messages.ConsumeToken{Token: tok.Token, Intent: in})
	check.NoError(t, err)
	if second.(messages.ConsumeTokenResult).OK {
		t.Fatal("token must be single-use")
	}
}
