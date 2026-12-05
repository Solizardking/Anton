package main

import (
	"fmt"
	"os"
	"os/signal"
	"syscall"

	"ergo.services/ergo"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/app"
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

	ch := make(chan os.Signal, 1)
	signal.Notify(ch, syscall.SIGINT, syscall.SIGTERM)
	<-ch
	node.Stop()
	return nil
}
