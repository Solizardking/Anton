package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/Solizardking/aristotle-agent/ergo/backend"
	"github.com/Solizardking/aristotle-agent/ergo/config"
)

func fakeBackend(t *testing.T, secret string) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/health":
			_, _ = w.Write([]byte(`{"ok":true}`))
		case "/api/runs/watchers":
			if r.Header.Get("Authorization") != "Bearer "+secret {
				http.Error(w, `{"detail":"unauthorized"}`, http.StatusUnauthorized)
				return
			}
			_, _ = w.Write([]byte(`{"watchers":[],"audit":[]}`))
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(srv.Close)
	return srv
}

func get(t *testing.T, h http.Handler) (int, healthReport) {
	t.Helper()
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	var rep healthReport
	if err := json.Unmarshal(rec.Body.Bytes(), &rep); err != nil {
		t.Fatal(err)
	}
	return rec.Code, rep
}

func TestHealthOKWithServiceCredential(t *testing.T) {
	srv := fakeBackend(t, "svc-secret-for-test")
	api := backend.New(srv.URL)
	api.ServiceSecret = "svc-secret-for-test"
	code, rep := get(t, healthHandler(config.Config{Mode: config.ModeMock, BackendURL: srv.URL}, api))
	if code != 200 || !rep.OK || !rep.BackendHealth || !rep.BackendAuthed || rep.Mode != "mock" {
		t.Fatalf("got %d %+v", code, rep)
	}
}

func TestHealthFailsWithoutServiceCredential(t *testing.T) {
	srv := fakeBackend(t, "svc-secret-for-test")
	api := backend.New(srv.URL)
	api.ServiceSecret = ""
	code, rep := get(t, healthHandler(config.Config{Mode: config.ModeMock, BackendURL: srv.URL}, api))
	if code != 503 || rep.OK || !rep.BackendHealth || rep.BackendAuthed {
		t.Fatalf("got %d %+v", code, rep)
	}
}
