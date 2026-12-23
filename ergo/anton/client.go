// Package anton is a small client for the Anton API. It never approves anything and never talks to the prover itself.
package anton

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// Proved is the only property status that counts as a pass.
const Proved = "PROVED"

type Client struct {
	BaseURL string
	Secret  string // ANTON_SERVICE_SECRET; sent as a bearer token and never logged
	HTTP    *http.Client
	Poll    time.Duration
}

func New(baseURL, secret string) *Client {
	return &Client{BaseURL: strings.TrimRight(baseURL, "/"), Secret: secret, HTTP: &http.Client{Timeout: 30 * time.Second}, Poll: 5 * time.Second}
}

type Property struct {
	Name   string `json:"name"`
	Status string `json:"status"`
	Why    string `json:"why"`
}

type Run struct {
	ID         string     `json:"id"`
	Status     string     `json:"status"`
	Error      string     `json:"error"`
	Properties []Property `json:"properties"`
	View       struct {
		Label      string `json:"label"`
		HasVerdict bool   `json:"has_verdict"`
		Active     bool   `json:"active"`
	} `json:"run"`
}

// AllProved is true only for a run that has a verdict and proved every property.
func (r Run) AllProved() bool {
	if !r.View.HasVerdict || len(r.Properties) == 0 {
		return false
	}
	for _, p := range r.Properties {
		if p.Status != Proved {
			return false
		}
	}
	return true
}

type Project struct {
	ID       string `json:"id"`
	Name     string `json:"name"`
	Approval struct {
		SpecPresent bool   `json:"spec_present"`
		Approved    bool   `json:"approved"`
		Reason      string `json:"reason"`
	} `json:"approval"`
}

func (c *Client) Health(ctx context.Context) error {
	return c.do(ctx, http.MethodGet, "/api/setup", nil)
}

func (c *Client) Project(ctx context.Context, id string) (p Project, err error) {
	return p, c.do(ctx, http.MethodGet, "/api/bundles/"+url.PathEscape(id), &p)
}

// Prove starts a run and waits for it to end. A project whose rules a person has not approved is refused.
func (c *Client) Prove(ctx context.Context, projectID string) (run Run, err error) {
	p, err := c.Project(ctx, projectID)
	if err != nil {
		return run, err
	}
	if p.Approval.SpecPresent && !p.Approval.Approved {
		return run, fmt.Errorf("not started: %s", p.Approval.Reason)
	}
	if err = c.do(ctx, http.MethodPost, "/api/bundles/"+url.PathEscape(projectID)+"/runs", &run); err != nil {
		return run, err
	}
	for run.View.Active {
		select {
		case <-ctx.Done():
			return run, ctx.Err()
		case <-time.After(c.Poll):
		}
		next := Run{}
		if err = c.do(ctx, http.MethodGet, "/api/runs/"+url.PathEscape(run.ID), &next); err != nil {
			return run, err
		}
		run = next
	}
	return run, nil
}

func (c *Client) do(ctx context.Context, method, path string, dest any) error {
	req, err := http.NewRequestWithContext(ctx, method, c.BaseURL+path, bytes.NewReader(nil))
	if err != nil {
		return err
	}
	if c.Secret != "" {
		req.Header.Set("Authorization", "Bearer "+c.Secret)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return err
	}
	if resp.StatusCode >= 300 {
		var e struct {
			Detail string `json:"detail"`
		}
		_ = json.Unmarshal(body, &e)
		return fmt.Errorf("%s %s: %s: %s", method, path, resp.Status, e.Detail)
	}
	if dest == nil {
		return nil
	}
	return json.Unmarshal(body, dest)
}
