"""Settings, read from the environment once at startup.

Keys are not settings. LEAN_PROVER_API_KEY, GATEWAY_API_KEY and OPENROUTER_API_KEY are read from the environment by the
code that uses them, at the moment it uses them, and nothing here stores, returns or logs them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_DYNAMIC_ENVIRONMENT_ID = "70790161-7909-43dc-9d2b-47c67956d943"


@dataclass
class Settings:
    data_dir: Path = Path("var")
    stream_interval_seconds: float = 1.0
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    static_dir: Path | None = None
    max_upload_bytes: int = 20 * 1024 * 1024
    max_upload_files: int = 2000
    # Dynamic auth (environment id is public, not a secret).
    dynamic_environment_id: str = DEFAULT_DYNAMIC_ENVIRONMENT_ID
    dynamic_issuer: str = f"app.dynamicauth.com/{DEFAULT_DYNAMIC_ENVIRONMENT_ID}"
    dynamic_audience: str = DEFAULT_DYNAMIC_ENVIRONMENT_ID
    dynamic_jwks_url: str = (
        f"https://app.dynamicauth.com/api/v0/sdk/{DEFAULT_DYNAMIC_ENVIRONMENT_ID}/.well-known/jwks"
    )
    dynamic_jwks: dict[str, Any] | None = None  # test fixture; skips the network JWKS fetch
    service_secret: str | None = None  # Ergo shared secret; never logged or returned
    # Dynamic user ids that may see every project and have no limits. Empty = nobody.
    operators: frozenset[str] = frozenset()
    max_bundles_per_user: int = 100
    max_bundle_bytes_per_user: int = 200 * 1024 * 1024
    max_lean_files: int = 20  # per run
    bundles_per_hour: int = 30
    runs_per_hour: int = 10  # proof runs and Lean drafts together

    @classmethod
    def from_env(cls) -> "Settings":
        static = os.environ.get("ANTON_STATIC_DIR")
        cors = os.environ.get("ANTON_CORS_ORIGINS")
        s = cls(
            data_dir=Path(os.environ.get("ANTON_DATA_DIR", "var")).resolve(),
            static_dir=Path(static).resolve() if static else None,
            dynamic_environment_id=(os.environ.get("DYNAMIC_ENVIRONMENT_ID") or DEFAULT_DYNAMIC_ENVIRONMENT_ID).strip(),
            service_secret=(os.environ.get("ANTON_SERVICE_SECRET") or "").strip() or None,
            operators=frozenset(u.strip() for u in os.environ.get("ANTON_OPERATORS", "").split(",") if u.strip()),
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
