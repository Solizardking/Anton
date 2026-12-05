package verdict

import (
	"testing"

	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

func TestOutOfBudgetIsNotAVerdict(t *testing.T) {
	tv := ClassifyTask("OUT_OF_BUDGET")
	if tv.HasVerdict || tv.Label != NoVerdictLabel || !tv.Partial {
		t.Fatalf("OUT_OF_BUDGET must not be a verdict: %+v", tv)
	}
	sum := Summarize("OUT_OF_BUDGET", []messages.Property{
		{Name: "trade_cap", Status: "PROVED"},
	})
	if sum.HasVerdict || sum.Overall != NoVerdictLabel {
		t.Fatalf("summary must not treat OUT_OF_BUDGET as a verdict: %+v", sum)
	}
	if sum.Properties[0].Status != "PROVED" || !sum.Properties[0].IsPass {
		t.Fatalf("already-listed property must pass through exactly: %+v", sum.Properties[0])
	}
}

func TestPropertyStatusIsNotRewritten(t *testing.T) {
	cp := ClassifyProperty(messages.Property{Name: "p", Status: "FAILED"})
	if cp.Status != "FAILED" {
		t.Fatalf("status rewritten to %q", cp.Status)
	}
	if cp.Kind != "unresolved" || cp.IsPass {
		t.Fatalf("FAILED is unresolved, not a pass: %+v", cp)
	}
	if ClassifyProperty(messages.Property{Status: "PROVED"}).IsPass == false {
		t.Fatal("PROVED must be a pass")
	}
}
