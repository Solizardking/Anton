// Package config loads operator settings from the environment.
// API key values are never stored, logged, or returned — only a presence flag.
package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"
)

const (
	DefaultCapCredits = 300
	MaxCapCredits     = 5000
	DefaultConfirmTTL = 10 * time.Minute

	EnvMode        = "ARISTOTLE_MODE"
	EnvDefaultCap  = "ARISTOTLE_DEFAULT_CAP_CREDITS"
	EnvMaxCap      = "ARISTOTLE_MAX_CAP_CREDITS"
	EnvAristotleKey = "ARISTOTLE_API_KEY"
	EnvAnthropicKey = "ANTHROPIC_API_KEY"
	EnvBackendURL   = "ARISTOTLE_BACKEND_URL"

	DefaultBackendURL = "http://127.0.0.1:8000"
)

type Mode string

const (
	ModeMock Mode = "mock"
	ModeLive Mode = "live"
)

// Config is safe to log or inspect: it never holds secret values.
type Config struct {
	Mode                   Mode
	DefaultCapCredits      int
	MaxCapCredits          int
	ConfirmTTL             time.Duration
	AristotleKeyConfigured bool
	AnthropicKeyConfigured bool
	BackendURL             string
}

func Default() Config {
	return Config{
		Mode:              ModeMock,
		DefaultCapCredits: DefaultCapCredits,
		MaxCapCredits:     MaxCapCredits,
		ConfirmTTL:        DefaultConfirmTTL,
		BackendURL:        DefaultBackendURL,
	}
}

func FromEnv() (Config, error) {
	c := Default()
	mode := strings.TrimSpace(strings.ToLower(os.Getenv(EnvMode)))
	if mode == "" {
		mode = string(ModeMock)
	}
	if mode != string(ModeMock) && mode != string(ModeLive) {
		return Config{}, fmt.Errorf("%s must be 'mock' or 'live', not %q", EnvMode, mode)
	}
	c.Mode = Mode(mode)

	var err error
	if c.DefaultCapCredits, err = envCredits(EnvDefaultCap, DefaultCapCredits); err != nil {
		return Config{}, err
	}
	if c.MaxCapCredits, err = envCredits(EnvMaxCap, MaxCapCredits); err != nil {
		return Config{}, err
	}
	if c.MaxCapCredits < c.DefaultCapCredits {
		return Config{}, fmt.Errorf("%s (%d) must be >= %s (%d)", EnvMaxCap, c.MaxCapCredits, EnvDefaultCap, c.DefaultCapCredits)
	}

	c.AristotleKeyConfigured = keyConfigured(EnvAristotleKey)
	c.AnthropicKeyConfigured = keyConfigured(EnvAnthropicKey)
	if u := strings.TrimRight(strings.TrimSpace(os.Getenv(EnvBackendURL)), "/"); u != "" {
		c.BackendURL = u
	}
	return c, nil
}

func keyConfigured(name string) bool {
	v, ok := os.LookupEnv(name)
	return ok && strings.TrimSpace(v) != ""
}

func envCredits(name string, fallback int) (int, error) {
	raw := strings.TrimSpace(os.Getenv(name))
	if raw == "" {
		return fallback, nil
	}
	f, err := strconv.ParseFloat(raw, 64)
	if err != nil {
		return 0, fmt.Errorf("invalid %s: %w", name, err)
	}
	if f < 0 {
		return 0, fmt.Errorf("%s must be >= 0", name)
	}
	return int(f), nil
}
