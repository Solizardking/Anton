// Command anton-ergo proves several Anton projects and prints what came back.
//
//	ANTON_URL=https://anton.crust.trade ANTON_SERVICE_SECRET=... anton-ergo <project id> [<project id> ...]
//
// It exits with 0 when every project is fully proved, 1 when some properties are unresolved, and 2 when any run has no verdict.
package main

import (
	"context"
	"fmt"
	"os"
	"os/signal"
	"syscall"

	"github.com/Solizardking/Anton/ergo/anton"
	"github.com/Solizardking/Anton/ergo/fleet"
)

func main() {
	ids := os.Args[1:]
	if len(ids) == 0 {
		fmt.Fprintln(os.Stderr, "usage: anton-ergo <project id> [<project id> ...]")
		os.Exit(2)
	}
	url := os.Getenv("ANTON_URL")
	if url == "" {
		url = "http://127.0.0.1:8000"
	}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	client := anton.New(url, os.Getenv("ANTON_SERVICE_SECRET"))
	code := 0
	err := fleet.Prove(ctx, client.Prove, ids, 4, func(r fleet.Result) {
		switch {
		case r.Err != nil:
			fmt.Printf("%s: no verdict: %v\n", r.ProjectID, r.Err)
			code = 2
		case !r.Run.View.HasVerdict:
			fmt.Printf("%s: %s %s\n", r.ProjectID, r.Run.View.Label, r.Run.Error)
			code = 2
		default:
			fmt.Printf("%s: run %s\n", r.ProjectID, r.Run.ID)
			for _, p := range r.Run.Properties {
				fmt.Printf("  %-10s %s  %s\n", p.Status, p.Name, p.Why)
			}
			if !r.Run.AllProved() {
				code = max(code, 1)
			}
		}
	})
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		code = 2
	}
	os.Exit(code)
}
