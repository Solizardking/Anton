// Package verdict classifies Aristotle outcomes without rewriting them.
//
// Rules (aligned with aristotle_api.verdicts):
//   - A property's Status string is never rewritten.
//   - Only PROVED counts as a pass.
//   - OUT_OF_BUDGET and COMPLETE_WITH_ERRORS are billing/partial stops,
//     not a verification verdict.
package verdict

import (
	"strings"

	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

const NoVerdictLabel = "no verdict / partial"

var propertyKind = map[string]string{
	"PROVED":      "proved",
	"REFUTED":     "refuted",
	"UNRESOLVED":  "unresolved",
	"FAILED":      "unresolved",
	"IN_PROGRESS": "in_progress",
	"REMOVED":     "removed",
}

var (
	partial = map[string]struct{}{"OUT_OF_BUDGET": {}, "COMPLETE_WITH_ERRORS": {}}
	running = map[string]struct{}{"QUEUED": {}, "IN_PROGRESS": {}}
)

type TaskView struct {
	Status     string
	Label      string
	HasVerdict bool
	Partial    bool
	Running    bool
}

func ClassifyProperty(p messages.Property) messages.ClassifiedProperty {
	status := p.Status
	if status == "" {
		status = "UNKNOWN"
	}
	kind, ok := propertyKind[strings.ToUpper(status)]
	if !ok {
		kind = "unknown"
	}
	return messages.ClassifiedProperty{
		Name:   p.Name,
		Status: status, // exact, never rewritten
		Kind:   kind,
		IsPass: kind == "proved",
	}
}

func ClassifyTask(status string) TaskView {
	raw := status
	if raw == "" {
		raw = "UNKNOWN"
	}
	s := strings.ToUpper(raw)
	view := TaskView{Status: raw}
	switch {
	case s == "COMPLETE":
		view.Label, view.HasVerdict = "complete", true
	case has(partial, s):
		view.Label, view.Partial = NoVerdictLabel, true
	case has(running, s):
		view.Label, view.Running = "running", true
	case s == "CANCELED":
		view.Label = "canceled (no verdict)"
	case s == "FAILED":
		view.Label = "failed (no verdict)"
	default:
		view.Label = "unknown (no verdict)"
	}
	return view
}

func Summarize(taskStatus string, props []messages.Property) messages.ClassifyResult {
	tv := ClassifyTask(taskStatus)
	out := messages.ClassifyResult{
		TaskStatus: tv.Status,
		Label:      tv.Label,
		HasVerdict: tv.HasVerdict,
	}
	counts := map[string]int{}
	allProved := tv.HasVerdict && len(props) > 0
	for _, p := range props {
		cp := ClassifyProperty(p)
		out.Properties = append(out.Properties, cp)
		counts[cp.Kind]++
		if cp.Kind != "proved" {
			allProved = false
		}
	}
	switch {
	case !tv.HasVerdict:
		out.Overall = tv.Label
	case allProved:
		out.Overall = "all properties PROVED"
	case counts["refuted"] > 0:
		out.Overall = "REFUTED"
	default:
		out.Overall = "not all properties PROVED"
	}
	return out
}

func has(m map[string]struct{}, k string) bool {
	_, ok := m[k]
	return ok
}
