package credit

import (
	"errors"
	"testing"

	"github.com/Solizardking/aristotle-agent/ergo/config"
)

func TestApproveCapDefaultAndMax(t *testing.T) {
	g := New(config.Default())

	got, err := g.ApproveCap(0)
	if err != nil || got != 300 {
		t.Fatalf("default cap: got %d, %v; want 300, nil", got, err)
	}
	if _, err := g.ApproveCap(5000); err != nil {
		t.Fatalf("max cap should be allowed: %v", err)
	}
	if _, err := g.ApproveCap(5001); !errors.Is(err, ErrOverMaxCap) {
		t.Fatalf("over max: got %v, want ErrOverMaxCap", err)
	}
	if _, err := g.ApproveCap(-1); !errors.Is(err, ErrInvalidCap) {
		t.Fatalf("negative: got %v, want ErrInvalidCap", err)
	}
}

func TestAllowSpendRefusesOverCap(t *testing.T) {
	g := New(config.Default())
	if err := g.AllowSpend(300, 0, 300); err != nil {
		t.Fatalf("spend equal to cap should pass: %v", err)
	}
	if err := g.AllowSpend(300, 200, 101); !errors.Is(err, ErrOverCap) {
		t.Fatalf("over cap: got %v, want ErrOverCap", err)
	}
}
