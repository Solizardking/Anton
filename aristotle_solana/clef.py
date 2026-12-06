"""Clef System One client — fast typed judgements from the Clef decision
models in our gateway catalog (kind "decisions").

Models (env CLAWD_CLEF_MODEL, default "openrouter/cloudflare/clef"; also
clef-flash / clef-omni under the same prefix). Transport is the same
gateway-first / OpenRouter-direct chain as aristotle_solana.llm — no new
credentials: GATEWAY_API_KEY, falling back to OPENROUTER_API_KEY.

A Clef answer is ADVISORY. It is a quick System One judgement (choice /
score / noul-style yes-no), recorded where the pipeline makes a decision;
it never overrides a hard gate (the prover-only fail-closed rule in
aristotle_api.main does not consult Clef).
"""

from __future__ import annotations

import json
import os

from . import llm

DEFAULT_CLEF_MODEL = "openrouter/cloudflare/clef"

_SYSTEM = (
    "You are a System One decision model. Answer with ONLY a JSON object, no prose: "
    '{"choice": "<one of the given options, or yes/no>", "confidence": <0.0-1.0>, '
    '"score": <0.0-1.0 or null>, "rationale": "<one short sentence>"}'
)


class ClefError(llm.LLMError):
    """The Clef model answered, but not in the expected JSON shape."""


class ClefClient:
    def __init__(self, model: str | None = None, *, env: dict | None = None, opener=None) -> None:
        self.model = model or os.environ.get("CLAWD_CLEF_MODEL", DEFAULT_CLEF_MODEL)
        self._env = env
        self._opener = opener

    @classmethod
    def from_env(cls) -> "ClefClient | None":
        """A client when a transport key is configured, else None (Clef is opt-in by key presence)."""
        if not llm.select_providers():
            return None
        return cls()

    def decide(self, question: str, options: list[str] | None = None) -> dict:
        """Ask one System One question. Returns {choice, confidence, score, rationale, model}.

        options=None is a noul-style yes/no question (choice is "yes" or "no").
        """
        opts = options or ["yes", "no"]
        user = f"Question: {question}\nOptions: {', '.join(opts)}\nPick exactly one option."
        text = llm.chat_completion(
            [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}],
            self.model, max_tokens=512, timeout=60, env=self._env, opener=self._opener)
        try:
            data = json.loads(text[text.index("{"): text.rindex("}") + 1])
        except (ValueError, json.JSONDecodeError) as exc:
            raise ClefError(f"clef answer was not JSON: {text[:200]!r}") from exc
        choice = str(data.get("choice", "")).strip()
        if choice not in opts:
            raise ClefError(f"clef choice {choice!r} is not one of {opts}")
        def _num(v):
            try:
                return max(0.0, min(1.0, float(v)))
            except (TypeError, ValueError):
                return None
        return {"choice": choice, "confidence": _num(data.get("confidence")),
                "score": _num(data.get("score")), "rationale": str(data.get("rationale", ""))[:300],
                "model": self.model}

    def triage_remaining(self, *, closed: int, remaining: list[dict], prover_only: bool) -> dict:
        """The prover-first decision point: after our prover ran, what is the
        sensible next step for the lemmas it could not close? Advisory only —
        in prover-only mode the recorded advice can recommend retry/fail, it
        cannot make the Harmonic lane reachable."""
        names = ", ".join(f"{r.get('lemma')} ({r.get('file')})" for r in remaining) or "(none)"
        options = ["retry_prover", "fail_closed"] + ([] if prover_only else ["escalate_harmonic"])
        q = (f"Our own Lean prover closed {closed} lemma(s). Still unproved: {names}. "
             f"{'Harmonic escalation is disabled (prover-only mode). ' if prover_only else ''}"
             "What is the best next step?")
        return self.decide(q, options)
