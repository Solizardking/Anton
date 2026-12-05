// Package messages holds the contracts between supervisor actors.
package messages

const (
	ActionSubmit   = "submit"
	ActionContinue = "continue"
)

// Intent is the exact confirmation payload. JSON field order is fixed so the
// digest is stable. Empty strings are encoded, not omitted.
type Intent struct {
	Action     string `json:"action"`
	ProjectID  string `json:"project_id"`
	CapCredits int    `json:"cap_credits"`
	Name       string `json:"name"`
	Prompt     string `json:"prompt"`
	BundleHash string `json:"bundle_hash"`
	BundleID   string `json:"bundle_id"`
}

type CheckCap struct {
	Requested      int
	AlreadySpent   int
	AdditionalSpend int
}

type CheckCapResult struct {
	OK       bool
	Cap      int
	Reason   string
}

type IssueToken struct {
	Intent Intent
}

type IssueTokenResult struct {
	OK        bool
	Token     string
	TTLSeconds int
	Reason    string
}

type ConsumeToken struct {
	Token  string
	Intent Intent
}

type ConsumeTokenResult struct {
	OK     bool
	Reason string
}

type Submit struct {
	Token  string
	Intent Intent
}

type Property struct {
	Name   string
	Status string
}

type Question struct {
	QuestionID  string
	Content     string
	Suggestions []string
	State       string
}

type SubmitResult struct {
	OK          bool
	Reason      string
	Mode        string
	TaskStatus  string
	ProjectID   string
	RecordID    string
	BillingStop bool
	HasVerdict  bool
	Label       string
	Properties  []Property
	Questions   []Question
}

type GenerateVault struct {
	Name   string
	OutDir string
}

type GenerateVaultResult struct {
	OK       bool
	Reason   string
	BundleID string
	Name     string
}

type ProposeFix struct {
	ProjectID string
	Refuted   []string
}

type ProposeFixResult struct {
	OK     bool
	Prompt string
	Apply  bool
	Reason string
}

type Classify struct {
	TaskStatus string
	Properties []Property
}

type ClassifyResult struct {
	TaskStatus  string
	Label       string
	HasVerdict  bool
	Overall     string
	Properties  []ClassifiedProperty
}

type ClassifiedProperty struct {
	Name   string
	Status string
	Kind   string
	IsPass bool
}
