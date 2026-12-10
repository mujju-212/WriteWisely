"""
services/secrets_manager.py — Layered Secret Management & URL Safety Utilities

Resolution priority for secrets:
1. File-based secret path via `<NAME>_FILE` or `/run/secrets/<name>` (Docker/K8s/Cloud Run)
2. Environment variable (`os.getenv(name)`)
3. Safe default (development only; production fails fast on weak/missing critical secrets)
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets as py_secrets
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger("writewisely.secrets")

_WEAK_SECRET_VALUES = {
    "",
    "dev-secret-key",
    "secret",
    "changeme",
    "change-this-to-a-strong-random-secret",
    "your-secret-key-here-min-32-characters",
}


class SecretConfigurationError(RuntimeError):
    """Raised when required secrets are missing or insecure in production."""


class SecretManager:
    """Centralized, audit-safe secret loader with production fail-fast checks."""

    def __init__(self, app_env: str = "development", secrets_dir: str = "/run/secrets"):
        self.app_env = (app_env or "development").strip().lower()
        self.secrets_dir = Path(secrets_dir)
        self._ephemeral_cache: dict[str, str] = {}

    @property
    def is_production(self) -> bool:
        return self.app_env in {"prod", "production"}

    def get_secret(
        self,
        name: str,
        default: str = "",
        *,
        required_in_prod: bool = False,
        min_length: int = 0,
        generate_ephemeral_in_dev: bool = False,
    ) -> str:
        """Resolve a secret from secret-file mount or environment variable."""
        value = self._read_from_file_env(name)
        if value is None:
            value = self._read_from_secrets_dir(name)
        if value is None:
            raw = os.getenv(name)
            value = raw.strip() if isinstance(raw, str) else ""

        is_weak = (not value) or (value.lower() in _WEAK_SECRET_VALUES) or (
            min_length > 0 and len(value) < min_length
        )

        if is_weak:
            if self.is_production and required_in_prod:
                raise SecretConfigurationError(
                    f"Required secret '{name}' is missing or insecure in production "
                    f"(min_length={min_length}). Configure via secret file or environment."
                )
            if generate_ephemeral_in_dev:
                if name not in self._ephemeral_cache:
                    self._ephemeral_cache[name] = py_secrets.token_urlsafe(48)
                    logger.warning(
                        "Secret '%s' is unset or weak in %s mode; generated ephemeral runtime secret.",
                        name,
                        self.app_env,
                    )
                return self._ephemeral_cache[name]
            return default

        return value

    def _read_from_file_env(self, name: str) -> Optional[str]:
        file_var = os.getenv(f"{name}_FILE", "").strip()
        if not file_var:
            return None
        path = Path(file_var)
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8").strip()
            except OSError as exc:
                logger.warning("Could not read secret file for %s: %s", name, exc)
        return None

    def _read_from_secrets_dir(self, name: str) -> Optional[str]:
        for candidate in (self.secrets_dir / name, self.secrets_dir / name.lower()):
            if candidate.is_file():
                try:
                    return candidate.read_text(encoding="utf-8").strip()
                except OSError:
                    continue
        return None


def constant_time_compare(a: str, b: str) -> bool:
    """Timing-safe string comparison for invite codes, OTPs, and tokens."""
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def redact_secret(value: str, visible_tail: int = 4) -> str:
    """Return a log-safe redacted representation of a secret."""
    if not value:
        return "<unset>"
    if len(value) <= visible_tail:
        return "****"
    return f"{'*' * 8}{value[-visible_tail:]}"


def sanitize_redirect_url(raw_url: Optional[str], default: str = "/lab") -> str:
    """
    Validate a post-auth redirect target to prevent open-redirect attacks.
    Allows only same-origin relative paths starting with a single '/'.
    """
    if not raw_url or not isinstance(raw_url, str):
        return default
    candidate = raw_url.strip()
    if not candidate or len(candidate) > 512:
        return default
    if "\\" in candidate or "\r" in candidate or "\n" in candidate:
        return default
    if not candidate.startswith("/") or candidate.startswith("//"):
        return default
    parsed = urlparse(candidate)
    if parsed.scheme or parsed.netloc:
        return default
    return candidate
