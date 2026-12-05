package config

import "testing"

func TestFromEnvDefaultsToMockAndStandardCaps(t *testing.T) {
	t.Setenv(EnvMode, "")
	t.Setenv(EnvDefaultCap, "")
	t.Setenv(EnvMaxCap, "")
	t.Setenv(EnvAristotleKey, "")
	t.Setenv(EnvAnthropicKey, "")
	t.Setenv(EnvBackendURL, "")

	c, err := FromEnv()
	if err != nil {
		t.Fatal(err)
	}
	if c.Mode != ModeMock {
		t.Fatalf("default mode: got %q, want %q", c.Mode, ModeMock)
	}
	if c.DefaultCapCredits != DefaultCapCredits || c.MaxCapCredits != MaxCapCredits {
		t.Fatalf("caps: got %d/%d, want %d/%d", c.DefaultCapCredits, c.MaxCapCredits, DefaultCapCredits, MaxCapCredits)
	}
	if c.AristotleKeyConfigured || c.AnthropicKeyConfigured {
		t.Fatal("empty key env must not report configured")
	}
	if c.BackendURL != DefaultBackendURL {
		t.Fatalf("backend url: got %q, want %q", c.BackendURL, DefaultBackendURL)
	}
}

func TestFromEnvRejectsUnknownMode(t *testing.T) {
	t.Setenv(EnvMode, "mainnet")
	if _, err := FromEnv(); err == nil {
		t.Fatal("expected error for invalid mode")
	}
}

func TestKeyConfiguredIsPresenceOnly(t *testing.T) {
	t.Setenv(EnvMode, "mock")
	t.Setenv(EnvAristotleKey, "not-a-real-key-for-tests")
	c, err := FromEnv()
	if err != nil {
		t.Fatal(err)
	}
	if !c.AristotleKeyConfigured {
		t.Fatal("expected key presence flag")
	}
}
