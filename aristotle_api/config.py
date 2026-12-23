"""Settings, read from the environment once at startup.

The Aristotle API key is deliberately NOT a setting: aristotlelib reads ARISTOTLE_API_KEY (or its own
credentials store) itself, inside the server process. Nothing here stores, returns or logs it.
It is only relevant at all for the opt-in Harmonic fallback (ARISTOTLE_PROVER_ONLY=false AND
ARISTOTLE_ALLOW_HARMONIC_FALLBACK=true); the default prover-only mode never touches Harmonic.
LLM keys (GATEWAY_API_KEY / OPENROUTER_API_KEY) are likewise read from the environment at call
time by aristotle_solana.llm, never stored here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_DYNAMIC_ENVIRONMENT_ID = "70790161-7909-43dc-9d2b-47c67956d943"


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    mode: str = "mock"  # "mock" (default, no network) or "live" (real Aristotle via aristotlelib)
    data_dir: Path = Path("var")
    default_cap_credits: float = 300.0
    max_cap_credits: float = 5000.0
    cap_poll_seconds: float = 15.0
    confirm_ttl_seconds: int = 600
    stream_interval_seconds: float = 3.0
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    static_dir: Path | None = None
    max_upload_bytes: int = 20 * 1024 * 1024
    max_upload_files: int = 2000
    runs_table: str | None = None  # DynamoDB table name; sqlite under data_dir when unset
    aws_region: str | None = None
    require_prover_first: bool = True  # Lean bundles must go through our own prover before Aristotle
    prover_only: bool = True  # our prover is the ONLY prover: a live run it cannot verify fails closed
    allow_harmonic_fallback: bool = False  # Harmonic/aristotlelib only when prover_only is off AND this is on
    clef_model: str = "openrouter/cloudflare/clef"  # Clef System One model (gateway catalog id)
    # Dynamic auth (environment id is public, not a secret).
    dynamic_environment_id: str = DEFAULT_DYNAMIC_ENVIRONMENT_ID
    dynamic_issuer: str = f"app.dynamicauth.com/{DEFAULT_DYNAMIC_ENVIRONMENT_ID}"
    dynamic_audience: str = DEFAULT_DYNAMIC_ENVIRONMENT_ID
    dynamic_jwks_url: str = (
        f"https://app.dynamicauth.com/api/v0/sdk/{DEFAULT_DYNAMIC_ENVIRONMENT_ID}/.well-known/jwks"
    )
    dynamic_jwks: dict[str, Any] | None = None  # test fixture; skips the network JWKS fetch
    service_secret: str | None = None  # Ergo shared secret; never logged or returned
    # Dynamic user ids that may see every project and, in live mode, spend credits. Empty = nobody.
    operators: frozenset[str] = frozenset()
    max_bundles_per_user: int = 100
    max_bundle_bytes_per_user: int = 200 * 1024 * 1024
    max_prover_files: int = 20  # Lean files with holes sent to our prover in one request
    bundles_per_hour: int = 30
    prover_runs_per_hour: int = 10

    @classmethod
    def from_env(cls) -> "Settings":
        mode = os.environ.get("ARISTOTLE_MODE", "mock").strip().lower()
        if mode not in {"mock", "live"}:
            raise SystemExit(f"ARISTOTLE_MODE must be 'mock' or 'live', not {mode!r}")
        static = os.environ.get("ARISTOTLE_APP_STATIC_DIR")
        cors = os.environ.get("ARISTOTLE_APP_CORS_ORIGINS")
        s = cls(
            mode=mode,
            data_dir=Path(os.environ.get("ARISTOTLE_APP_DATA_DIR", "var")).resolve(),
            default_cap_credits=float(os.environ.get("ARISTOTLE_DEFAULT_CAP_CREDITS", "300")),
            max_cap_credits=float(os.environ.get("ARISTOTLE_MAX_CAP_CREDITS", "5000")),
            cap_poll_seconds=float(os.environ.get("ARISTOTLE_CAP_POLL_SECONDS", "15")),
            static_dir=Path(static).resolve() if static else None,
            runs_table=(os.environ.get("ARISTOTLE_RUNS_TABLE") or "").strip() or None,
            require_prover_first=_bool("ARISTOTLE_REQUIRE_PROVER_FIRST", True),
            prover_only=_bool("ARISTOTLE_PROVER_ONLY", True),
            allow_harmonic_fallback=_bool("ARISTOTLE_ALLOW_HARMONIC_FALLBACK", False),
            clef_model=(os.environ.get("CLAWD_CLEF_MODEL") or "openrouter/cloudflare/clef").strip(),
            aws_region=(os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "").strip() or None,
            dynamic_environment_id=(os.environ.get("DYNAMIC_ENVIRONMENT_ID") or DEFAULT_DYNAMIC_ENVIRONMENT_ID).strip(),
            service_secret=(os.environ.get("ARISTOTLE_SERVICE_SECRET") or "").strip() or None,
            operators=frozenset(u.strip() for u in os.environ.get("ARISTOTLE_OPERATORS", "").split(",") if u.strip()),
        )
        env_id = s.dynamic_environment_id
        s.dynamic_issuer = (os.environ.get("DYNAMIC_ISSUER") or f"app.dynamicauth.com/{env_id}").strip()
        s.dynamic_audience = (os.environ.get("DYNAMIC_AUDIENCE") or env_id).strip()
        s.dynamic_jwks_url = (
            os.environ.get("DYNAMIC_JWKS_URL")
            or f"https://app.dynamicauth.com/api/v0/sdk/{env_id}/.well-known/jwks"
        ).strip()
        raw_jwks = (os.environ.get("DYNAMIC_JWKS_JSON") or "").strip()
        if raw_jwks:
            import json
            s.dynamic_jwks = json.loads(raw_jwks)
        if cors:
            s.cors_origins = [o.strip() for o in cors.split(",") if o.strip()]
        return s
