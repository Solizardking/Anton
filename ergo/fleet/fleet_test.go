package fleet

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/Solizardking/Anton/ergo/anton"
)

func server(t *testing.T) *anton.Client {
	polls := map[string]int{}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer s" {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		view := func(status string, active, verdict bool) map[string]any {
			return map[string]any{"label": strings.ToLower(status), "active": active, "has_verdict": verdict}
		}
		var out map[string]any
		switch p := r.URL.Path; {
		case p == "/api/bundles/new":
			out = map[string]any{"approval": map[string]any{"spec_present": true, "approved": false, "reason": "the rules have not been approved yet"}}
		case strings.HasSuffix(p, "/runs") && r.Method == http.MethodPost:
			if strings.Contains(p, "/new/") {
				t.Error("a run was started without an approval")
			}
			out = map[string]any{"id": "r_" + strings.Split(p, "/")[3], "status": "QUEUED", "run": view("QUEUED", true, false)}
		case strings.HasPrefix(p, "/api/bundles/"):
			out = map[string]any{"approval": map[string]any{"spec_present": true, "approved": true}}
		default:
			polls[p]++
			props := []map[string]any{{"name": "a", "status": "PROVED"}}
			if strings.HasSuffix(p, "r_half") {
				props = append(props, map[string]any{"name": "b", "status": "UNRESOLVED"})
			}
			out = map[string]any{"id": strings.TrimPrefix(p, "/api/runs/"), "status": "RUNNING", "run": view("RUNNING", true, false), "properties": props}
			if polls[p] > 1 {
				out["status"], out["run"] = "COMPLETE", view("COMPLETE", false, true)
				if strings.HasSuffix(p, "r_broken") {
					out["status"], out["run"] = "FAILED", view("FAILED", false, false)
				}
			}
		}
		_ = json.NewEncoder(w).Encode(out)
	}))
	t.Cleanup(srv.Close)
	c := anton.New(srv.URL, "s")
	c.Poll = time.Millisecond
	return c
}

func TestProve(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	c := server(t)
	got := map[string]Result{}
	crashed := false
	f := func(ctx context.Context, id string) (anton.Run, error) {
		if id == "crash" {
			crashed = true
			panic("boom")
		}
		return c.Prove(ctx, id)
	}
	// One worker, so the projects after the crash show that they are not lost.
	if err := Prove(ctx, f, []string{"good", "crash", "half", "broken", "new"}, 1, func(r Result) { got[r.ProjectID] = r }); err != nil {
		t.Fatal(err, got)
	}
	if !crashed || got["crash"].Err == nil {
		t.Error("a crash must be reported")
	}
	if !got["good"].Run.AllProved() || got["half"].Run.AllProved() || got["broken"].Run.AllProved() {
		t.Errorf("wrong verdicts: %+v", got)
	}
	if err := got["new"].Err; err == nil || !strings.Contains(err.Error(), "approved") {
		t.Errorf("an unapproved project must be refused, got %v", err)
	}
}

func TestSecretIsNeeded(t *testing.T) {
	c := server(t)
	c.Secret = "wrong"
	if err := c.Health(context.Background()); err == nil {
		t.Error("expected an error")
	}
}
