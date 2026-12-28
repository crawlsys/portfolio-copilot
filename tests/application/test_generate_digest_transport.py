"""Digest model transport (no DB): OpenRouter by default, any OpenAI-compatible
chat/completions URL when one is passed. HTTP is answered by an in-process
mock transport, so no socket is opened."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from trading.application.signals import generate_digest as gd

GATEWAY_URL = "http://litellm.local-ai.svc.cluster.local:4000/v1/chat/completions"
MODEL_TEXT = "# Daily Digest\n\n## TL;DR\n- Hold.\n\nPUSH: HOLD — nothing to do."


def _mock_api(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Capture the one request _call_openrouter makes and answer it."""
    seen: dict[str, Any] = {}
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": MODEL_TEXT}}]})

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        gd.httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )
    return seen


@pytest.mark.asyncio
async def test_call_defaults_to_openrouter(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _mock_api(monkeypatch)

    text, push = await gd._call_openrouter("context", "or-key", "anthropic/claude-opus-4.8")

    assert seen["url"] == gd.OPENROUTER_URL
    assert seen["url"].startswith("https://openrouter.ai/")
    assert seen["auth"] == "Bearer or-key"
    assert seen["body"]["model"] == "anthropic/claude-opus-4.8"
    assert seen["body"]["messages"][1]["content"] == "context"
    assert (text, push) == (MODEL_TEXT.rsplit("PUSH:", 1)[0].rstrip(), "HOLD — nothing to do.")


@pytest.mark.asyncio
async def test_call_posts_to_the_given_gateway_url(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _mock_api(monkeypatch)

    text, push = await gd._call_openrouter("context", "gw-key", "zai-glm", api_url=GATEWAY_URL)

    assert seen["url"] == GATEWAY_URL
    assert seen["auth"] == "Bearer gw-key"
    assert seen["body"]["model"] == "zai-glm"
    assert seen["body"]["max_tokens"] == gd.DIGEST_MAX_TOKENS_DEFAULT == 6000
    assert text.startswith("# Daily Digest")
    assert push == "HOLD — nothing to do."


@pytest.mark.asyncio
async def test_call_uses_the_token_budget_it_is_given(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _mock_api(monkeypatch)

    await gd._call_openrouter("context", "gw-key", "zai-glm", api_url=GATEWAY_URL, max_tokens=16000)

    assert seen["body"]["max_tokens"] == 16000
