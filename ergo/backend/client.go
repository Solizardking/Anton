// Package backend is an HTTP client for this repo's FastAPI app (PR #1).
// It never talks to Aristotle, aristotlelib, or Anthropic directly, and it
// never sends API keys.
package backend

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

type Client struct {
	BaseURL       string
	HTTP          *http.Client
	ServiceSecret string // ARISTOTLE_SERVICE_SECRET; never logged
}

func New(baseURL string) *Client {
	u := strings.TrimRight(strings.TrimSpace(baseURL), "/")
	if u == "" {
		u = "http://127.0.0.1:8000"
	}
	secret := strings.TrimSpace(os.Getenv("ARISTOTLE_SERVICE_SECRET"))
	return &Client{
		BaseURL:       u,
		HTTP:          &http.Client{Timeout: 30 * time.Second},
		ServiceSecret: secret,
	}
}

type CodegenRequest struct {
	Name      string `json:"name"`
	RunCargo  bool   `json:"run_cargo"`
}

type CodegenResult struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Kind string `json:"kind"`
}

type SubmitPayload struct {
	BundleID     string  `json:"bundle_id"`
	Name         string  `json:"name"`
	Prompt       *string `json:"prompt,omitempty"`
	Scope        string  `json:"scope"`
	CapCredits   float64 `json:"cap_credits"`
	CancelAtCap  bool    `json:"cancel_at_cap"`
	Questions    bool    `json:"questions"`
}

type PrepareResult struct {
	ConfirmationToken string         `json:"confirmation_token"`
	Summary           map[string]any `json:"summary"`
}

type SubmitResult struct {
	ProjectID string `json:"project_id"`
	TaskID    string `json:"task_id"`
	RecordID  string `json:"record_id"`
}

type Question struct {
	QuestionID  string   `json:"question_id"`
	Content     string   `json:"content"`
	Suggestions []string `json:"suggestions"`
	State       string   `json:"state"`
	Response    *string  `json:"response"`
}

type Property struct {
	Name   string `json:"name"`
	Status string `json:"status"`
	Kind   string `json:"kind"`
	Why    any    `json:"why"`
}

type RunView struct {
	Status     string `json:"status"`
	Label      string `json:"label"`
	HasVerdict bool   `json:"has_verdict"`
}

type ProjectDetail struct {
	Run         RunView          `json:"run"`
	Properties  []Property       `json:"properties"`
	Questions   []Question       `json:"questions"`
	Summary     map[string]any   `json:"summary"`
	BillingStop bool             `json:"billing_stop"`
	Project     map[string]any   `json:"project"`
}

type FixPrompt struct {
	FixPrompt string   `json:"fix_prompt"`
	Note      string   `json:"note"`
	Refuted   []string `json:"refuted"`
}

type Record struct {
	RecordID    string         `json:"record_id"`
	ProjectID   string         `json:"project_id"`
	Status      string         `json:"status"`
	BillingStop bool           `json:"billing_stop"`
	CapCredits  float64        `json:"cap_credits"`
	Properties  []Property     `json:"properties"`
	Run         RunView        `json:"run"`
	Summary     map[string]any `json:"summary"`
}

func (c *Client) Health() (map[string]any, error) {
	var out map[string]any
	return out, c.get("/api/health", &out)
}

// AuthCheck makes one read-only authenticated call (no submit, no credits). It
// proves the service credential is accepted by the backend.
func (c *Client) AuthCheck() error {
	return c.get("/api/runs/watchers", nil)
}

func (c *Client) Codegen(name string) (CodegenResult, error) {
	if name == "" {
		name = "risk_vault"
	}
	var out CodegenResult
	err := c.post("/api/codegen", CodegenRequest{Name: name, RunCargo: false}, &out)
	return out, err
}

func (c *Client) PrepareSubmit(p SubmitPayload) (PrepareResult, error) {
	if p.Scope == "" {
		p.Scope = "supplied_code_only"
	}
	var out PrepareResult
	err := c.post("/api/runs/submit/prepare", p, &out)
	return out, err
}

func (c *Client) Submit(p SubmitPayload, confirmationToken string) (SubmitResult, error) {
	if p.Scope == "" {
		p.Scope = "supplied_code_only"
	}
	body := map[string]any{
		"bundle_id":           p.BundleID,
		"name":                p.Name,
		"scope":               p.Scope,
		"cap_credits":         p.CapCredits,
		"cancel_at_cap":       p.CancelAtCap,
		"questions":           p.Questions,
		"confirmation_token":  confirmationToken,
	}
	if p.Prompt != nil {
		body["prompt"] = *p.Prompt
	}
	var out SubmitResult
	err := c.post("/api/runs/submit", body, &out)
	return out, err
}

func (c *Client) Project(id string) (ProjectDetail, error) {
	var out ProjectDetail
	err := c.get("/api/projects/"+id, &out)
	return out, err
}

func (c *Client) Questions(id string) ([]Question, error) {
	var out struct {
		Questions []Question `json:"questions"`
	}
	err := c.get("/api/projects/"+id+"/questions", &out)
	return out.Questions, err
}

func (c *Client) FixPrompt(id string) (FixPrompt, error) {
	var out FixPrompt
	err := c.get("/api/projects/"+id+"/fix-prompt?apply=false", &out)
	return out, err
}

func (c *Client) Record(id string) (Record, error) {
	var out Record
	err := c.get("/api/runs/records/"+id, &out)
	return out, err
}

func (c *Client) get(path string, dest any) error {
	req, err := http.NewRequest(http.MethodGet, c.BaseURL+path, nil)
	if err != nil {
		return err
	}
	return c.do(req, dest)
}

func (c *Client) post(path string, payload any, dest any) error {
	raw, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	req, err := http.NewRequest(http.MethodPost, c.BaseURL+path, bytes.NewReader(raw))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	return c.do(req, dest)
}

func (c *Client) do(req *http.Request, dest any) error {
	if c.ServiceSecret != "" {
		req.Header.Set("Authorization", "Bearer "+c.ServiceSecret)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 2<<20))
	if err != nil {
		return err
	}
	if resp.StatusCode >= 300 {
		return fmt.Errorf("backend %s %s: %s: %s", req.Method, req.URL.Path, resp.Status, truncate(body, 400))
	}
	if dest == nil || len(body) == 0 {
		return nil
	}
	return json.Unmarshal(body, dest)
}

func truncate(b []byte, n int) string {
	s := string(b)
	if len(s) > n {
		return s[:n] + "…"
	}
	return s
}
