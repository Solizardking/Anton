// Package credit enforces the verification spend cap.
package credit

import (
	"errors"
	"fmt"
	"sync"

	"github.com/Solizardking/aristotle-agent/ergo/config"
)

var (
	ErrInvalidCap = errors.New("cap must be positive")
	ErrOverMaxCap = errors.New("requested cap exceeds ARISTOTLE_MAX_CAP_CREDITS")
	ErrOverCap    = errors.New("spend would exceed the approved cap")
)

// Gate is safe for concurrent use.
type Gate struct {
	mu         sync.Mutex
	defaultCap int
	maxCap     int
}

func New(cfg config.Config) *Gate {
	d, m := cfg.DefaultCapCredits, cfg.MaxCapCredits
	if d <= 0 {
		d = config.DefaultCapCredits
	}
	if m <= 0 {
		m = config.MaxCapCredits
	}
	return &Gate{defaultCap: d, maxCap: m}
}

func (g *Gate) DefaultCap() int { return g.defaultCap }
func (g *Gate) MaxCap() int     { return g.maxCap }

// ApproveCap returns the cap that will be used. A requested value of 0 means
// the default cap. Anything above the hard max is refused.
func (g *Gate) ApproveCap(requested int) (int, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.approve(requested)
}

func (g *Gate) approve(requested int) (int, error) {
	cap := requested
	if cap == 0 {
		cap = g.defaultCap
	}
	if cap < 0 {
		return 0, ErrInvalidCap
	}
	if cap > g.maxCap {
		return 0, fmt.Errorf("%w (%d > %d)", ErrOverMaxCap, cap, g.maxCap)
	}
	return cap, nil
}

// AllowSpend checks that a further debit fits under an already approved cap.
func (g *Gate) AllowSpend(approvedCap, alreadySpent, additional int) error {
	g.mu.Lock()
	defer g.mu.Unlock()
	cap, err := g.approve(approvedCap)
	if err != nil {
		return err
	}
	if alreadySpent < 0 || additional < 0 {
		return ErrInvalidCap
	}
	if alreadySpent+additional > cap {
		return fmt.Errorf("%w (%d + %d > %d)", ErrOverCap, alreadySpent, additional, cap)
	}
	return nil
}
