package backend_test

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"

	"github.com/Solizardking/aristotle-agent/ergo/backend"
)

type fake struct {
	mu        sync.Mutex
	prepares  int
	submits   int
	answers   int
	codegens  int
	token     string
	projectID string
	status    string
	billing   bool
	questions []backend.Question
	properties []backend.Property
}

func (f *fake) handler(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	w.Header().Set("Content-Type", "application/json")
	switch {
	case r.Method == http.MethodPost && r.URL.Path == "/api/codegen":
		f.codegens++
		io.WriteString(w, `{"id":"bundle-1","name":"risk_vault","kind":"rust"}`)
	case r.Method == http.MethodPost && r.URL.Path == "/api/runs/submit/prepare":
		f.prepares++
		f.token = "backend-token-1"
		io.WriteString(w, `{"confirmation_token":"backend-token-1","expires_in_seconds":600,"summary":{"mode":"mock"}}`)
	case r.Method == http.MethodPost && r.URL.Path == "/api/runs/submit":
		f.submits++
		var body map[string]any
		json.NewDecoder(r.Body).Decode(&body)
		if body["confirmation_token"] != f.token {
			http.Error(w, `{"detail":"bad token"}`, http.StatusConflict)
			return
		}
		if _, ok := body["api_key"]; ok || hasKeyHeader(r) {
			http.Error(w, "must not send keys", http.StatusBadRequest)
			return
		}
		f.projectID = "mock-0001"
		io.WriteString(w, `{"project_id":"mock-0001","task_id":"t1","record_id":"rec-1"}`)
	case r.Method == http.MethodGet && r.URL.Path == "/api/projects/mock-0001":
		status := f.status
		if status == "" {
			status = "COMPLETE"
		}
		props := f.properties
		if props == nil {
			props = []backend.Property{{Name: "no_panic", Status: "PROVED"}}
		}
		json.NewEncoder(w).Encode(map[string]any{
			"run":          map[string]any{"status": status, "label": label(status), "has_verdict": status == "COMPLETE"},
			"properties":   props,
			"questions":    f.questions,
			"billing_stop": f.billing || status == "OUT_OF_BUDGET",
			"summary":      map[string]any{"overall": status},
		})
	case r.Method == http.MethodGet && r.URL.Path == "/api/projects/mock-0001/questions":
		json.NewEncoder(w).Encode(map[string]any{"questions": f.questions})
	case r.Method == http.MethodGet && r.URL.Path == "/api/projects/mock-0001/fix-prompt":
		io.WriteString(w, `{"fix_prompt":"propose a fix without applying it","note":"proposal only; nothing was sent","refuted":["trade_cap"]}`)
	case r.Method == http.MethodPost && len(r.URL.Path) > 20 && r.URL.Path[len(r.URL.Path)-7:] == "/answer":
		f.answers++
		io.WriteString(w, `{"state":"ANSWERED"}`)
	case r.Method == http.MethodGet && r.URL.Path == "/api/runs/records/rec-1":
		io.WriteString(w, `{"record_id":"rec-1","project_id":"mock-0001","status":"COMPLETE","billing_stop":false}`)
	default:
		http.NotFound(w, r)
	}
}

func hasKeyHeader(r *http.Request) bool {
	for k := range r.Header {
		lk := k
		if lk == "X-Api-Key" || lk == "Authorization" {
			return r.Header.Get(k) != ""
		}
	}
	return false
}

func label(status string) string {
	if status == "OUT_OF_BUDGET" {
		return "no verdict / partial"
	}
	return status
}

func startFake(t *testing.T, f *fake) *backend.Client {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(f.handler))
	t.Cleanup(srv.Close)
	return backend.New(srv.URL)
}

func TestCodegenAndSubmitRoundTrip(t *testing.T) {
	f := &fake{}
	c := startFake(t, f)
	gen, err := c.Codegen("risk_vault")
	if err != nil || gen.ID != "bundle-1" {
		t.Fatalf("codegen: %#v %v", gen, err)
	}
	prep, err := c.PrepareSubmit(backend.SubmitPayload{BundleID: gen.ID, Name: "demo", CapCredits: 300, CancelAtCap: true, Questions: true})
	if err != nil || prep.ConfirmationToken == "" {
		t.Fatalf("prepare: %#v %v", prep, err)
	}
	sub, err := c.Submit(backend.SubmitPayload{BundleID: gen.ID, Name: "demo", CapCredits: 300, CancelAtCap: true, Questions: true}, prep.ConfirmationToken)
	if err != nil || sub.ProjectID != "mock-0001" || sub.RecordID != "rec-1" {
		t.Fatalf("submit: %#v %v", sub, err)
	}
	d, err := c.Project(sub.ProjectID)
	if err != nil || d.Run.Status != "COMPLETE" {
		t.Fatalf("project: %#v %v", d, err)
	}
	if f.answers != 0 {
		t.Fatal("client must not auto-answer questions")
	}
}

func TestClientSurfacesQuestionsWithoutAnswering(t *testing.T) {
	f := &fake{status: "IN_PROGRESS", questions: []backend.Question{{
		QuestionID: "mock-q-1", Content: "MOCK QUESTION: Should `now` be treated as non-decreasing?",
		Suggestions: []string{"Non-decreasing, as SPEC.md says."}, State: "PENDING",
	}}}
	c := startFake(t, f)
	d, err := c.Project("mock-0001")
	if err != nil {
		t.Fatal(err)
	}
	if len(d.Questions) != 1 || d.Questions[0].Content[:13] != "MOCK QUESTION" {
		t.Fatalf("questions: %#v", d.Questions)
	}
	if f.answers != 0 {
		t.Fatal("must not answer")
	}
}

func TestClientReportsOutOfBudgetBillingStop(t *testing.T) {
	f := &fake{status: "OUT_OF_BUDGET", billing: true, properties: []backend.Property{{Name: "trade_cap", Status: "PROVED"}}}
	c := startFake(t, f)
	d, err := c.Project("mock-0001")
	if err != nil {
		t.Fatal(err)
	}
	if !d.BillingStop || d.Run.Status != "OUT_OF_BUDGET" || d.Run.HasVerdict {
		t.Fatalf("billing stop: %#v", d)
	}
	if d.Properties[0].Status != "PROVED" {
		t.Fatalf("verbatim property: %#v", d.Properties)
	}
}

func TestClientSendsServiceSecret(t *testing.T) {
	var gotAuth string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotAuth = r.Header.Get("Authorization")
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"ok":true}`))
	}))
	t.Cleanup(srv.Close)
	c := backend.New(srv.URL)
	c.ServiceSecret = "test-service-secret-not-a-jwt"
	if _, err := c.Health(); err != nil {
		t.Fatal(err)
	}
	if gotAuth != "Bearer test-service-secret-not-a-jwt" {
		t.Fatalf("Authorization: got %q", gotAuth)
	}
}
