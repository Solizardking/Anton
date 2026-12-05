// Package project issues and consumes one-time per-project confirmation tokens.
package project

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"sync"
	"time"

	"github.com/Solizardking/aristotle-agent/ergo/config"
	"github.com/Solizardking/aristotle-agent/ergo/messages"
)

var (
	ErrTokenRequired        = errors.New("confirmation token is required; issue a token and confirm first")
	ErrTokenUnknownOrUsed   = errors.New("confirmation token is unknown or already used")
	ErrTokenExpired         = errors.New("confirmation token expired; issue and confirm again")
	ErrTokenActionMismatch  = errors.New("confirmation token was issued for a different action")
	ErrTokenPayloadMismatch = errors.New("request does not match what was confirmed; issue and confirm again")
)

type clockFunc func() time.Time

type entry struct {
	digest    string
	action    string
	expiresAt time.Time
}

// Gate is safe for concurrent use. consume burns the token on first use,
// whether the payload matches or not.
type Gate struct {
	mu      sync.Mutex
	ttl     time.Duration
	clock   clockFunc
	tokens  map[string]entry
}

func New(cfg config.Config) *Gate {
	ttl := cfg.ConfirmTTL
	if ttl <= 0 {
		ttl = config.DefaultConfirmTTL
	}
	return &Gate{
		ttl:    ttl,
		clock:  time.Now,
		tokens: make(map[string]entry),
	}
}

// WithClock is for tests.
func (g *Gate) WithClock(c clockFunc) *Gate {
	g.clock = c
	return g
}

func Digest(intent messages.Intent) (string, error) {
	raw, err := json.Marshal(intent)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:]), nil
}

func (g *Gate) Issue(intent messages.Intent) (token string, ttl time.Duration, err error) {
	d, err := Digest(intent)
	if err != nil {
		return "", 0, err
	}
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		return "", 0, err
	}
	token = base64.RawURLEncoding.EncodeToString(buf)

	g.mu.Lock()
	defer g.mu.Unlock()
	now := g.clock()
	g.gc(now)
	g.tokens[token] = entry{digest: d, action: intent.Action, expiresAt: now.Add(g.ttl)}
	return token, g.ttl, nil
}

func (g *Gate) Consume(token string, intent messages.Intent) error {
	if token == "" {
		return ErrTokenRequired
	}
	d, err := Digest(intent)
	if err != nil {
		return err
	}

	g.mu.Lock()
	ent, ok := g.tokens[token]
	if ok {
		delete(g.tokens, token) // burned on any attempt
	}
	now := g.clock()
	g.mu.Unlock()

	if !ok {
		return ErrTokenUnknownOrUsed
	}
	if now.After(ent.expiresAt) {
		return ErrTokenExpired
	}
	if ent.action != intent.Action {
		return ErrTokenActionMismatch
	}
	if ent.digest != d {
		return ErrTokenPayloadMismatch
	}
	return nil
}

func (g *Gate) gc(now time.Time) {
	for k, e := range g.tokens {
		if now.After(e.expiresAt) {
			delete(g.tokens, k)
		}
	}
}
