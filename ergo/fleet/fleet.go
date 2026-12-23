// Package fleet runs several projects at once under an Ergo supervisor. Every project gets a result, also when the
// code working on it crashes.
package fleet

import (
	"context"
	"fmt"

	"ergo.services/ergo"
	"ergo.services/ergo/act"
	"ergo.services/ergo/app"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/Anton/ergo/anton"
)

type Result struct {
	ProjectID string
	Run       anton.Run
	Err       error
}

type prove struct {
	ctx       context.Context
	projectID string
	reply     chan<- Result
}

type proveFunc func(ctx context.Context, projectID string) (anton.Run, error)

type worker struct {
	act.Actor
	prove proveFunc
}

func (w *worker) HandleMessage(from gen.PID, message any) error {
	if m, ok := message.(prove); ok {
		m.reply <- w.one(m)
	}
	return nil
}

// one turns a panic into a result. Letting it end the worker would lose the projects still in its mailbox.
func (w *worker) one(m prove) (r Result) {
	r.ProjectID = m.projectID
	defer func() {
		if p := recover(); p != nil {
			r.Err = fmt.Errorf("the worker crashed: %v", p)
		}
	}()
	r.Run, r.Err = w.prove(m.ctx, m.projectID)
	return r
}

type supervisor struct {
	act.Supervisor
	workers int
	prove   proveFunc
}

func name(i int) gen.Atom { return gen.Atom(fmt.Sprintf("prover_%d", i)) }

func (s *supervisor) Init(args ...any) (act.SupervisorSpec, error) {
	spec := act.SupervisorSpec{Type: act.SupervisorTypeOneForOne,
		Restart: act.SupervisorRestart{Strategy: act.SupervisorStrategyPermanent, Intensity: 10, Period: 10}}
	for i := 0; i < s.workers; i++ {
		spec.Children = append(spec.Children, act.SupervisorChildSpec{Name: name(i), Factory: func() gen.ProcessBehavior { return &worker{prove: s.prove} }})
	}
	return spec, nil
}

type application struct {
	app.Application
	workers int
	prove   proveFunc
}

func (a *application) Load(args ...any) (gen.ApplicationSpec, error) {
	return gen.ApplicationSpec{Name: "anton", Description: "Anton fleet", Mode: gen.ApplicationModePermanent,
		Group: []gen.ApplicationMemberSpec{{Name: "supervisor", Factory: func() gen.ProcessBehavior { return &supervisor{workers: a.workers, prove: a.prove} }}}}, nil
}

// Prove runs every project and calls report as each one ends, in whatever order that is.
func Prove(ctx context.Context, f proveFunc, projectIDs []string, workers int, report func(Result)) error {
	workers = max(1, min(workers, len(projectIDs)))
	node, err := ergo.StartNode("anton@localhost", gen.NodeOptions{
		Applications: []gen.ApplicationBehavior{&application{workers: workers, prove: f}},
		Network:      gen.NetworkOptions{Mode: gen.NetworkModeDisabled},
		Log:          gen.LogOptions{Level: gen.LogLevelWarning},
	})
	if err != nil {
		return err
	}
	defer node.StopForce()

	results := make(chan Result, len(projectIDs))
	for i, id := range projectIDs {
		if err := node.Send(name(i%workers), prove{ctx: ctx, projectID: id, reply: results}); err != nil {
			return err
		}
	}
	for range projectIDs {
		select {
		case r := <-results:
			report(r)
		case <-ctx.Done():
			return ctx.Err()
		}
	}
	return nil
}
