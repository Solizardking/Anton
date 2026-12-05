"""Settings, read from the environment once at startup.

The Aristotle API key is deliberately NOT a setting: aristotlelib reads ARISTOTLE_API_KEY (or its own
credentials store) itself, inside the server process. Nothing here stores, returns or logs it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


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
            aws_region=(os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "").strip() or None,
        )
        if cors:
            s.cors_origins = [o.strip() for o in cors.split(",") if o.strip()]
        return s
