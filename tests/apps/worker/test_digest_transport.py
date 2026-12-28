"""Which endpoint + key the daily digest job uses for its model call."""

from __future__ import annotations

from apps.common.settings import Settings
from apps.worker.jobs.generate_digest_job import digest_transport

GATEWAY = "http://litellm.local-ai.svc.cluster.local:4000"


def _settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "digest_via_gateway": False,
        "openrouter_api_key": "or-key",
        "litellm_base_url": GATEWAY,
        "llm_api_key": "gw-key",
    }
    return Settings(_env_file=None, **{**base, **overrides})  # type: ignore[arg-type]


def test_default_keeps_the_direct_openrouter_call() -> None:
    assert digest_transport(_settings()) == ("or-key", "")


def test_gateway_sends_the_digest_to_litellm_with_the_gateway_key() -> None:
    key, url = digest_transport(_settings(digest_via_gateway=True))

    assert key == "gw-key"
    assert url == f"{GATEWAY}/v1/chat/completions"


def test_gateway_tolerates_a_trailing_slash_on_the_base_url() -> None:
    _, url = digest_transport(_settings(digest_via_gateway=True, litellm_base_url=f"{GATEWAY}/"))

    assert url == f"{GATEWAY}/v1/chat/completions"


def test_setting_defaults_to_off_and_reads_its_env_var(monkeypatch) -> None:
    monkeypatch.delenv("DIGEST_VIA_GATEWAY", raising=False)
    assert Settings(_env_file=None).digest_via_gateway is False

    monkeypatch.setenv("DIGEST_VIA_GATEWAY", "true")
    assert Settings(_env_file=None).digest_via_gateway is True


def test_token_budget_defaults_to_6000_and_reads_its_env_var(monkeypatch) -> None:
    monkeypatch.delenv("DIGEST_MAX_TOKENS", raising=False)
    assert Settings(_env_file=None).digest_max_tokens == 6000

    monkeypatch.setenv("DIGEST_MAX_TOKENS", "16000")
    assert Settings(_env_file=None).digest_max_tokens == 16000
