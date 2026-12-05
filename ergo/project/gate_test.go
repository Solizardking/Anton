package project

import (
	"errors"
	"testing"
	"time"

	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

func intent() messages.Intent {
	return messages.Intent{
		Action:      messages.ActionSubmit,
		ProjectID:   "proj-1",
		CapCredits:  300,
		Name:        "demo",
		Prompt:      "verify SPEC.md",
		BundleHash:  "abc123",
	}
}

func TestConsumeRequiresToken(t *testing.T) {
	g := New(config.Default())
	if err := g.Consume("", intent()); !errors.Is(err, ErrTokenRequired) {
		t.Fatalf("got %v, want ErrTokenRequired", err)
	}
}

func TestTokenIsSingleUse(t *testing.T) {
	g := New(config.Default())
	in := intent()
	tok, _, err := g.Issue(in)
	if err != nil || tok == "" {
		t.Fatalf("issue: %q %v", tok, err)
	}
	if err := g.Consume(tok, in); err != nil {
		t.Fatalf("first consume: %v", err)
	}
	if err := g.Consume(tok, in); !errors.Is(err, ErrTokenUnknownOrUsed) {
		t.Fatalf("second consume: got %v, want ErrTokenUnknownOrUsed", err)
	}
}

func TestMismatchedPayloadBurnsToken(t *testing.T) {
	g := New(config.Default())
	in := intent()
	tok, _, err := g.Issue(in)
	if err != nil {
		t.Fatal(err)
	}
	bad := in
	bad.CapCredits = 500
	if err := g.Consume(tok, bad); !errors.Is(err, ErrTokenPayloadMismatch) {
		t.Fatalf("mismatch: got %v, want ErrTokenPayloadMismatch", err)
	}
	if err := g.Consume(tok, in); !errors.Is(err, ErrTokenUnknownOrUsed) {
		t.Fatalf("burned token must not work on retry: %v", err)
	}
}

func TestExpiredToken(t *testing.T) {
	now := time.Now()
	g := New(config.Config{ConfirmTTL: time.Minute}).WithClock(func() time.Time { return now })
	in := intent()
	tok, _, err := g.Issue(in)
	if err != nil {
		t.Fatal(err)
	}
	now = now.Add(2 * time.Minute)
	if err := g.Consume(tok, in); !errors.Is(err, ErrTokenExpired) {
		t.Fatalf("expired: got %v, want ErrTokenExpired", err)
	}
}
