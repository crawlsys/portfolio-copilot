"""App settings via pydantic-settings. Reads from env / .env file.

NEVER import this from trading.domain or trading.application — settings
are an adapter/composition concern (per architecture rules).

A `@field_validator(mode="before")` strips inline comments + whitespace from
every value, so `.env` files with trailing `# comment` text don't break
pydantic's strict bool/int parsers.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )

    @field_validator("*", mode="before")
    @classmethod
    def _strip_inline_comments(cls, v: Any) -> Any:
        """Strip trailing ' # comment' from string values + trim whitespace.

        Handles `.env` lines like `ALLOW_LIVE_TRADING=false  # always false in v1`
        that would otherwise fail pydantic's strict bool parser.
        """
        if isinstance(v, str):
            # Cut at the first ' #' or '\t#' sequence (a comment with leading ws).
            for sep in (" #", "\t#"):
                if sep in v:
                    v = v.split(sep, 1)[0]
            return v.strip()
        return v

    # App
    app_env: str = Field(default="dev")
    log_level: str = Field(default="INFO")
    broker_mode: str = Field(default="fake")  # fake | schwab
    allow_live_trading: bool = Field(default=False)  # always False in v1

    # Postgres
    database_url: str = Field(default="")

    # Garage / S3
    s3_endpoint_url: str = Field(default="")
    s3_bucket: str = Field(default="tracker-blobs")
    aws_access_key_id: str = Field(default="")
    aws_secret_access_key: str = Field(default="")

    # Schwab
    schwab_client_id: str = Field(default="")
    schwab_client_secret: str = Field(default="")
    schwab_redirect_uri: str = Field(default="http://localhost:8000/schwab/callback")
    # Path to the schwab-py native token file (mounted as a secret in k8s).
    # Written by scripts/schwab_login.py; refreshed in place by schwab-py.
    schwab_token_path: str = Field(default="/etc/schwab/token.json")
    # The native k8s Secret the webhook writes the refreshed token.json into
    # (mounted by api/worker/mcp at /etc/schwab/token.json). The webhook's
    # ServiceAccount is RBAC-scoped to patch ONLY this Secret.
    schwab_token_secret_name: str = Field(default="tracker-schwab-token")
    pod_namespace: str = Field(default="tracker")
    # Account hash of the self-directed account — used by the recommendation
    # ledger's acted-on detector. Empty → detection is skipped (best-effort).
    self_directed_account_id: str = Field(default="")

    # Market data
    massive_api_key: str = Field(default="")
    fundamentals_source: str = Field(default="edgar")  # edgar | massive
    sec_user_agent: str = Field(default="")

    # Congressional data
    quiver_api_key: str = Field(default="")

    # LLM
    llm_provider: str = Field(default="")
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="")

    # Advisor council (persona analysts over point-in-time fundamentals).
    # Routes through the litellm gateway with llm_api_key; the alias decides
    # the upstream (advisor-frontier → Anthropic, swappable to local).
    advisor_model: str = Field(default="advisor-frontier")
    litellm_base_url: str = Field(default="http://localhost:4000")

    # Notifications
    push_provider: str = Field(default="")
    ntfy_server_url: str = Field(default="https://ntfy.sh")
    ntfy_topic: str = Field(default="")
    ntfy_auth_token: str = Field(default="")
    pushover_api_token: str = Field(default="")
    pushover_user_key: str = Field(default="")
    push_token: str = Field(default="")

    # Daily digest (frontier-model report via OpenRouter)
    openrouter_api_key: str = Field(default="")
    digest_model: str = Field(default="anthropic/claude-opus-4.8")
    # True sends the digest to the litellm gateway instead (litellm_base_url +
    # llm_api_key); digest_model is then a gateway alias.
    digest_via_gateway: bool = Field(default=False)
    # Output budget for the digest call. Models that reason before answering
    # spend part of it on hidden reasoning, so they need a larger budget
    # (zai-glm: 16000) or the digest is cut off at the cap.
    digest_max_tokens: int = Field(default=6000)
    digest_cash_to_deploy: str = Field(default="200000")
    digest_url: str = Field(default="https://trackdash.example.com/digest")
    # Digest chat — default model when the request doesn't pick one; falls back
    # to digest_model when empty (see apps/api/routes/digest_chat.py).
    chat_model: str = Field(default="")


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor. Tests can override via cache_clear()."""
    return Settings()
