// Package app defines the Aristotle Ergo application and its supervision tree.
package app

import (
	"ergo.services/ergo/act"
	"ergo.services/ergo/app"
	"ergo.services/ergo/gen"

	"github.com/Solizardking/aristotle-agent/ergo/actors"
	"github.com/Solizardking/aristotle-agent/ergo/backend"
	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/credit"
	"github.com/Solizardking/aristotle-agent/ergo/project"
)

const Name gen.Atom = "aristotle"

type App struct {
	app.Application
	cfg config.Config
}

func New(cfg config.Config) gen.ApplicationBehavior {
	if cfg.Mode == "" {
		cfg = config.Default()
	}
	return &App{cfg: cfg}
}

func (a *App) Load(args ...any) (gen.ApplicationSpec, error) {
	cfg := a.cfg
	if c := configFromArgs(args); c.Mode != "" {
		cfg = c
	}
	return gen.ApplicationSpec{
		Name:        Name,
		Description: "Aristotle formal-verification supervisor (beside FastAPI)",
		Version:     gen.Version{Name: "aristotle-ergo", Release: "0.1.0"},
		Mode:        gen.ApplicationModePermanent,
		Group: []gen.ApplicationMemberSpec{
			{Name: "supervisor", Factory: FactorySupervisor(cfg)},
		},
	}, nil
}

type Supervisor struct {
	act.Supervisor
	cfg config.Config
}

func FactorySupervisor(cfg config.Config) gen.ProcessFactory {
	return func() gen.ProcessBehavior { return &Supervisor{cfg: cfg} }
}

func (s *Supervisor) Init(args ...any) (act.SupervisorSpec, error) {
	cfg := s.cfg
	if c := configFromArgs(args); c.Mode != "" {
		cfg = c
	}
	if cfg.Mode == "" {
		cfg = config.Default()
	}
	creditGate := credit.New(cfg)
	projectGate := project.New(cfg)
	api := backend.New(cfg.BackendURL)
	return act.SupervisorSpec{
		Type: act.SupervisorTypeOneForOne,
		Restart: act.SupervisorRestart{
			Strategy:  act.SupervisorStrategyPermanent,
			Intensity: 5,
			Period:    10,
		},
		Children: []act.SupervisorChildSpec{
			{Name: actors.NameCreditGate, Factory: actors.FactoryCreditGate(creditGate)},
			{Name: actors.NameProjectGate, Factory: actors.FactoryProjectGate(projectGate)},
			{Name: actors.NameGenerator, Factory: actors.FactoryGenerator(api)},
			{Name: actors.NameVerifier, Factory: actors.FactoryVerifier(cfg, api)},
			{Name: actors.NameFixLoop, Factory: actors.FactoryFixLoop(api)},
			{Name: actors.NameReporter, Factory: actors.FactoryReporter()},
		},
	}, nil
}

func configFromArgs(args []any) config.Config {
	for _, a := range args {
		if c, ok := a.(config.Config); ok {
			return c
		}
		if c, ok := a.(*config.Config); ok && c != nil {
			return *c
		}
	}
	return config.Config{}
}
