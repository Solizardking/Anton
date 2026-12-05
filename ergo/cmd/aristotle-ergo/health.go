package main

import (
	"encoding/json"
	"net"
	"net/http"
	"time"

	"github.com/Solizardking/aristotle-agent/ergo/backend"
	"github.com/Solizardking/aristotle-agent/ergo/config"
)

// healthReport is what GET /healthz returns. It never contains secret values.
type healthReport struct {
	OK            bool   `json:"ok"`
	Mode          string `json:"mode"`
	BackendURL    string `json:"backend_url"`
	BackendHealth bool   `json:"backend_health"` // GET /api/health (public route)
	BackendAuthed bool   `json:"backend_authed"` // read-only authenticated route with the service credential
	Error         string `json:"error,omitempty"`
}

// healthHandler checks Ergo -> FastAPI over ARISTOTLE_BACKEND_URL, including the
// service credential. Read-only: no submit, no credits.
func healthHandler(cfg config.Config, api *backend.Client) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		rep := healthReport{Mode: string(cfg.Mode), BackendURL: cfg.BackendURL}
		if _, err := api.Health(); err != nil {
			rep.Error = err.Error()
		} else {
			rep.BackendHealth = true
			if err := api.AuthCheck(); err != nil {
				rep.Error = err.Error()
			} else {
				rep.BackendAuthed = true
			}
		}
		rep.OK = rep.BackendHealth && rep.BackendAuthed
		w.Header().Set("Content-Type", "application/json")
		if !rep.OK {
			w.WriteHeader(http.StatusServiceUnavailable)
		}
		_ = json.NewEncoder(w).Encode(rep)
	})
	return mux
}

// startHealth serves the health endpoint on addr (loopback only in the Fly image).
func startHealth(addr string, h http.Handler) (*http.Server, error) {
	ln, err := net.Listen("tcp", addr)
	if err != nil {
		return nil, err
	}
	srv := &http.Server{Handler: h, ReadHeaderTimeout: 5 * time.Second}
	go func() { _ = srv.Serve(ln) }()
	return srv, nil
}
