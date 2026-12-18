"""Redis + Dramatiq task queue with P0-P3 priorities, single-session lock, and Emergency Stop."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from enum import IntEnum
import os
from uuid import UUID

import dramatiq
from dramatiq.brokers.redis import RedisBroker
import redis

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from brph.adapters.browser_agent import (
    AsideCLIAdapter,
    AsideREPLAdapter,
    BrowserTask,
    TaskStatus,
)
from brph.config.settings import BRPHSettings
from brph.db.models import AgentRun, HunterJob
from brph.db.session import get_database_url

EMERGENCY_STOP_KEY = "brph:emergency_stop"
BROWSER_LOCK_KEY = "brph:browser_session_lock"


class JobPriority(IntEnum):
    """Queue priorities (lower number = higher priority in Dramatiq)."""

    P0_RECOVERY = 0
    P1_CANDIDATE = 10
    P2_DISCOVERY = 20
    P3_ANALYTICS = 30


def get_redis_url() -> str:
    """Return Redis URL from environment."""
    return os.getenv("BRPH_REDIS_URL", "redis://localhost:6379/0")


def get_redis_client() -> redis.Redis:
    """Create synchronous Redis client for control flags and locks."""
    return redis.Redis.from_url(get_redis_url(), decode_responses=True)


def is_emergency_stopped(client: redis.Redis | None = None) -> bool:
    """Check whether global emergency stop is active in Redis."""
    r = client or get_redis_client()
    return r.get(EMERGENCY_STOP_KEY) == "1"


def set_emergency_stop(enabled: bool, client: redis.Redis | None = None) -> bool:
    """Set or clear the global emergency stop flag in Redis."""
    r = client or get_redis_client()
    if enabled:
        r.set(EMERGENCY_STOP_KEY, "1")
    else:
        r.delete(EMERGENCY_STOP_KEY)
    return enabled


redis_broker = RedisBroker(url=get_redis_url())
dramatiq.set_broker(redis_broker)


async def _run_job_async(job_id: str) -> str:
    settings = BRPHSettings.from_env()
    r = get_redis_client()
    worker_engine = create_async_engine(get_database_url(), poolclass=NullPool)
    WorkerSession = async_sessionmaker(
        bind=worker_engine, class_=AsyncSession, expire_on_commit=False
    )

    try:
        if is_emergency_stopped(r) or settings.emergency_stop:
            async with WorkerSession() as db:
                job = await db.get(HunterJob, UUID(job_id))
                if job:
                    job.status = TaskStatus.STOPPED.value
                    job.error = "Halted by emergency_stop"
                    job.finished_at = datetime.now(timezone.utc)
                    await db.commit()
            return TaskStatus.STOPPED.value

        lock = r.lock(
            BROWSER_LOCK_KEY,
            timeout=settings.aside_cli.timeout_seconds + 30,
            blocking_timeout=5,
        )
        if not lock.acquire(blocking=True):
            raise RuntimeError("Could not acquire single-session browser lock")

        try:
            async with WorkerSession() as db:
                job = await db.get(HunterJob, UUID(job_id))
                if not job:
                    return "not_found"

                job.status = TaskStatus.RUNNING.value
                job.started_at = datetime.now(timezone.utc)
                run = AgentRun(
                    agent_name=str(job.config.get("agent", "market_scanner")),
                    job_id=job.id,
                    status=TaskStatus.RUNNING.value,
                    input=job.config,
                )
                db.add(run)
                await db.commit()

                adapter = (
                    AsideREPLAdapter(
                        settings.aside_cli,
                        emergency_stop_checker=lambda: is_emergency_stopped(r),
                    )
                    if settings.aside_cli.engine == "aside_repl"
                    else AsideCLIAdapter(
                        settings.aside_cli,
                        emergency_stop_checker=lambda: is_emergency_stopped(r),
                    )
                )
                task = BrowserTask(
                    task_id=str(job.id),
                    agent=str(job.config.get("agent", "market_scanner")),
                    target=str(job.config.get("target", "avito")),
                    action=str(job.config.get("action", "search_products")),
                    input=dict(job.config.get("input", {})),
                )
                result = await adapter.run_task(task)

                now = datetime.now(timezone.utc)
                job.status = result.status.value
                job.finished_at = (
                    None
                    if result.status == TaskStatus.NEEDS_HUMAN_INTERVENTION
                    else now
                )
                job.error = "; ".join(result.errors) if result.errors else None
                if result.session_id:
                    job.config = {**job.config, "aside_session_id": result.session_id}

                run.status = result.status.value
                run.output = {
                    "result": result.result,
                    "session_id": result.session_id,
                    "intervention_reason": result.intervention_reason,
                }
                run.error = job.error
                run.finished_at = now
                await db.commit()

                if (
                    result.status == TaskStatus.COMPLETED
                    and isinstance(result.result.get("items"), list)
                ):
                    from decimal import Decimal
                    from brph.agents.china_finder import ChinaFinder
                    from brph.agents.market_scanner import MarketScanner
                    from brph.config.settings import ProductCategory
                    from brph.db.models import Supplier
                    from brph.services.pipeline import ProductOrchestrator

                    cat_val = str(
                        job.config.get("input", {}).get("category", "shoes")
                    )
                    kws = job.config.get("input", {}).get("keywords") or []
                    saved_products = await MarketScanner(adapter).ingest_observations(
                        db,
                        category=ProductCategory(cat_val),
                        raw_items=result.result["items"],
                        keywords=[str(k) for k in kws],
                    )
                    # Automatically run China image search in small batches (up to 5) with pacing
                    china_finder = ChinaFinder(adapter)
                    for idx, prod in enumerate(saved_products[:5]):
                        if idx > 0:
                            await asyncio.sleep(3)
                        c_status, offers, _ = await china_finder.find_for_product(
                            db, prod, platforms=("taobao", "1688")
                        )
                        if c_status == TaskStatus.NEEDS_HUMAN_INTERVENTION and not offers:
                            continue
                        if offers:
                            from brph.api.app import _pick_best_offer

                            best_offer = _pick_best_offer(prod, offers)
                            if best_offer is None:
                                continue
                            sup = (
                                await db.get(Supplier, best_offer.supplier_id)
                                if best_offer.supplier_id
                                else None
                            )
                            await ProductOrchestrator.evaluate_candidate(
                                db,
                                prod,
                                best_offer,
                                exchange_rate_cny_rub=Decimal("13.00"),
                                target_selling_price_rub=prod.reference_price
                                or Decimal("3000.00"),
                                supplier=sup,
                            )

                return result.status.value
        finally:
            try:
                lock.release()
            except redis.exceptions.LockError:
                pass
    finally:
        await worker_engine.dispose()


@dramatiq.actor(queue_name="brph_browser", max_retries=1)
def execute_browser_job(job_id: str) -> str:
    """Dramatiq actor executing a single BRPH browser job."""
    return asyncio.run(_run_job_async(job_id))
