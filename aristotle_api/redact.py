"""Keep API keys out of logs and responses."""

from __future__ import annotations

import logging
import os
import re

_PATTERNS = [
    re.compile(r"(?i)(authorization|x-api-key|api[_-]?key)(\"?\s*[:=]\s*\"?)([^\s\"',}]+)"),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|arstl_[A-Za-z0-9_\-]{8,})\b"),
]


def redact(text: str) -> str:
    if not text:
        return text
    for name in ("ARISTOTLE_API_KEY", "GATEWAY_API_KEY", "OPENROUTER_API_KEY",
                 os.environ.get("LEAN_PROVER_KEY_ENV", "LEAN_PROVER_API_KEY")):
        key = os.environ.get(name)
        if key and len(key) >= 6:
            text = text.replace(key, "[REDACTED]")
    text = _PATTERNS[0].sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    text = _PATTERNS[1].sub("[REDACTED]", text)
    return text


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover
            return True
        clean = redact(msg)
        if clean != msg:
            record.msg, record.args = clean, None
        return True


def install() -> None:
    f = RedactFilter()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "aristotle", "aristotle_api", "httpx"):
        lg = logging.getLogger(name)
        if not any(isinstance(x, RedactFilter) for x in lg.filters):
            lg.addFilter(f)
        for h in lg.handlers:
            if not any(isinstance(x, RedactFilter) for x in h.filters):
                h.addFilter(f)
