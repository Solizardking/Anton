"""Clef System One client — fast typed judgements from the Clef decision
models in our gateway catalog (kind "decisions").

Off unless CLAWD_CLEF_MODEL names a model (for example "openrouter/cloudflare/clef-2"),
because those models are billed per call. Transport is the same
gateway-first / OpenRouter-direct chain as anton.llm — no new
credentials: GATEWAY_API_KEY, falling back to OPENROUTER_API_KEY.

A Clef answer is ADVISORY. It is a quick System One judgement (choice /
score / noul-style yes-no), recorded where the pipeline makes a decision;
it is shown as a suggestion and never changes a status.
"""

from __future__ import annotations

import json
import os

from . import llm

_SYSTEM = (
    "You are a System One decision model. Answer with ONLY a JSON object, no prose: "
    '{"choice": "<one of the given options, or yes/no>", "confidence": <0.0-1.0>, '
    '"score": <0.0-1.0 or null>, "rationale": "<one short sentence>"}'
)


class ClefError(llm.LLMError):
    """The Clef model answered, but not in the expected JSON shape."""


class ClefClient:
    def __init__(self, model: str, *, env: dict | None = None, opener=None) -> None:
        self.model = model
        self._env = env
        self._opener = opener

    @classmethod
    def from_env(cls) -> "ClefClient | None":
        """A client when a model is named and a key is set, else None."""
        model = (os.environ.get("CLAWD_CLEF_MODEL") or "").strip()
        return cls(model) if model and llm.select_providers() else None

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

    def next_step(self, proved: int, unresolved: list[dict]) -> dict:
        """A suggestion for the properties that are still open. Advice only: no status depends on it."""
        rows = "; ".join(f"{p.get('name')}: {p.get('why') or 'open'}" for p in unresolved[:20])
        return self.decide(f"A Lean prover proved {proved} properties. These are still unresolved: {rows}. What should the person try next?",
                           ["run_again", "split_into_smaller_lemmas", "check_the_statement", "write_the_missing_theorem"])
