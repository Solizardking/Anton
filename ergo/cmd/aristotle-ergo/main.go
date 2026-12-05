package main

import (
	"fmt"
	"os"
	"os/signal"
	"syscall"
	"time"

	"ergo.services/ergo"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/app"
	"github.com/Solizardking/aristotle-agent/ergo/backend"
	"github.com/Solizardking/aristotle-agent/ergo/config"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	cfg, err := config.FromEnv()
	if err != nil {
		return err
	}

	node, err := ergo.StartNode("aristotle-ergo@localhost", gen.NodeOptions{
		Applications: []gen.ApplicationBehavior{app.New(cfg)},
		Network:      gen.NetworkOptions{Mode: gen.NetworkModeDisabled},
		Log:          gen.LogOptions{Level: gen.LogLevelInfo},
	})
	if err != nil {
		return err
	}

	fmt.Printf("aristotle-ergo node started (mode=%s default_cap=%d max_cap=%d backend=%s). Sitting beside FastAPI; Ctrl-C to stop.\n",
		cfg.Mode, cfg.DefaultCapCredits, cfg.MaxCapCredits, cfg.BackendURL)

	// Optional read-only health endpoint (Fly binds it to loopback). Off by default.
	if addr := os.Getenv("ERGO_HEALTH_ADDR"); addr != "" {
		api := backend.New(cfg.BackendURL)
		api.HTTP.Timeout = 5 * time.Second
		if _, err := startHealth(addr, healthHandler(cfg, api)); err != nil {
			node.Stop()
			return err
		}
		fmt.Printf("health on %s/healthz\n", addr)
	}

	ch := make(chan os.Signal, 1)
	signal.Notify(ch, syscall.SIGINT, syscall.SIGTERM)
	<-ch
	node.Stop()
	return nil
}
