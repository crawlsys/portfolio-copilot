"""Daily digest job: generate the frontier-model digest, persist it, and push a
Pushover summary that links to the digest page on the dashboard."""

from __future__ import annotations

import asyncio
import logging
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from apps.common.settings import Settings, get_settings
from trading.adapters.ports.broker import BrokerPort
from trading.application.common.clock import SystemClock
from trading.application.common.unit_of_work import UnitOfWork
from trading.application.market_data.refresh_quotes import MarketDataPort, NoMarketData
from trading.application.signals.generate_digest import GenerateDigestCommand, execute
from trading.domain import Severity

_log = logging.getLogger(__name__)

GATEWAY_CHAT_PATH = "/v1/chat/completions"


def digest_transport(settings: Settings) -> tuple[str, str]:
    """(api_key, api_url) for the digest's model call.

    Default is the direct OpenRouter call with openrouter_api_key. With
    DIGEST_VIA_GATEWAY=true the same request goes to the litellm gateway
    (litellm_base_url + llm_api_key) and digest_model names a gateway alias.
    An empty api_url means OpenRouter.
    """
    if settings.digest_via_gateway:
        base = settings.litellm_base_url.rstrip("/")
        return settings.llm_api_key, f"{base}{GATEWAY_CHAT_PATH}"
    return settings.openrouter_api_key, ""


async def run_digest() -> None:
    """Generate today's digest and push a linked summary."""
    settings = get_settings()
    if not settings.database_url:
        _log.warning("DATABASE_URL not set — skipping digest generation")
        return

    engine = create_async_engine(
        settings.database_url.replace("+psycopg", "+psycopg_async"),
        poolclass=NullPool,
    )
    try:
        market_data: MarketDataPort = NoMarketData()
        if settings.massive_api_key:
            from trading.adapters.massive.client import MassiveClient  # noqa: PLC0415

            market_data = MassiveClient(api_key=settings.massive_api_key)

        # Live broker for the recommendation ledger's acted-on detection.
        # Only wired when Schwab is configured — the FakeBroker's seeded data
        # would produce bogus deltas. None → detection is skipped (best-effort).
        broker: BrokerPort | None = None
        if settings.broker_mode == "schwab" and settings.schwab_client_id:
            from trading.adapters.schwab.broker import SchwabBrokerAdapter  # noqa: PLC0415

            broker = SchwabBrokerAdapter(
                client_id=settings.schwab_client_id,
                client_secret=settings.schwab_client_secret,
                redirect_uri=settings.schwab_redirect_uri,
                token_path=settings.schwab_token_path,
            )

        async with AsyncSession(engine, expire_on_commit=False) as session:
            uow = UnitOfWork(session=session, clock=SystemClock(), correlation_id=uuid4())
            api_key, api_url = digest_transport(settings)
            async with uow:
                result = await execute(
                    GenerateDigestCommand(correlation_id=uow.correlation_id, actor="scheduler"),
                    uow=uow,
                    market_data=market_data,
                    openrouter_api_key=api_key,
                    model=settings.digest_model,
                    api_url=api_url,
                    max_tokens=settings.digest_max_tokens,
                    cash_to_deploy=settings.digest_cash_to_deploy,
                    broker=broker,
                    self_directed_account_id=settings.self_directed_account_id,
                )

        _log.info(
            "digest generated: %s — %d disclosures, by=%s, model=%s",
            result.digest_id,
            result.disclosures_count,
            result.generated_by,
            result.model,
        )
        _log.info("push excerpt: %s", result.push_excerpt)

        if settings.push_provider == "pushover" and settings.pushover_api_token:
            from trading.adapters.notifications.pushover import PushoverNotifier  # noqa: PLC0415

            notifier = PushoverNotifier(
                api_token=settings.pushover_api_token,
                user_key=settings.pushover_user_key,
            )
            await notifier.send(
                title=f"📊 Daily Digest — {result.digest_date.isoformat()}",
                body=result.push_excerpt,
                severity=Severity.INFO,
                tags=["digest"],
                click_url=settings.digest_url,
                html=False,
            )
            await notifier.aclose()
            _log.info("digest pushed via Pushover")
    finally:
        await engine.dispose()


def run_digest_sync() -> None:
    """Sync wrapper for the CronJob dispatcher."""
    asyncio.run(run_digest())
