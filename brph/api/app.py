"""FastAPI application for BRPH localhost CRM Dashboard."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from brph.adapters.browser_agent import AsideCLIAdapter, TaskStatus
from brph.api.schemas import (
    CategoryRuleResponse,
    CreateJobRequest,
    EmergencyStopRequest,
    EmergencyStopResponse,
    HealthResponse,
    JobResponse,
    OverviewResponse,
    ResumeJobRequest,
)
from brph.config.settings import BRPHSettings
from brph.db.models import (
    AvitoListing,
    HunterJob,
    ListingDraft,
    MarketProduct,
    Supplier,
)
from brph.db.session import get_db_session
from brph.workers.queue import (
    execute_browser_job,
    get_redis_client,
    is_emergency_stopped,
    set_emergency_stop,
)

app = FastAPI(
    title="BrickRunner CRM & Product Hunter API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
async def health(db: AsyncSession = Depends(get_db_session)) -> HealthResponse:
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    redis_status = "ok"
    emergency = False
    try:
        r = get_redis_client()
        r.ping()
        emergency = is_emergency_stopped(r)
    except Exception:
        redis_status = "error"

    return HealthResponse(
        status="ok" if db_status == "ok" and redis_status == "ok" else "degraded",
        database=db_status,
        redis=redis_status,
        emergency_stop=emergency,
    )


@app.get("/api/categories", response_model=list[CategoryRuleResponse])
async def list_categories() -> list[CategoryRuleResponse]:
    settings = BRPHSettings.from_env()
    return [
        CategoryRuleResponse(
            category=cat,
            min_margin_percent=rule.min_margin_percent,
            require_brand_proof=rule.require_brand_proof,
            theme_label=rule.theme_label,
        )
        for cat, rule in settings.category_rules.items()
    ]


@app.get("/api/overview", response_model=OverviewResponse)
async def get_overview(db: AsyncSession = Depends(get_db_session)) -> OverviewResponse:
    total_products = await db.scalar(select(func.count(MarketProduct.id))) or 0
    total_suppliers = await db.scalar(select(func.count(Supplier.id))) or 0
    ready_listings = (
        await db.scalar(
            select(func.count(ListingDraft.id)).where(
                ListingDraft.validation_status == "READY"
            )
        )
        or 0
    )
    published_listings = (
        await db.scalar(
            select(func.count(AvitoListing.id)).where(
                AvitoListing.status == "PUBLISHED"
            )
        )
        or 0
    )
    failed_jobs = (
        await db.scalar(
            select(func.count(HunterJob.id)).where(
                HunterJob.status == TaskStatus.FAILED.value
            )
        )
        or 0
    )
    intervention_jobs = (
        await db.scalar(
            select(func.count(HunterJob.id)).where(
                HunterJob.status == TaskStatus.NEEDS_HUMAN_INTERVENTION.value
            )
        )
        or 0
    )
    running_jobs = (
        await db.scalar(
            select(func.count(HunterJob.id)).where(
                HunterJob.status == TaskStatus.RUNNING.value
            )
        )
        or 0
    )
    return OverviewResponse(
        total_products=total_products,
        total_suppliers=total_suppliers,
        ready_listings=ready_listings,
        published_listings=published_listings,
        failed_jobs=failed_jobs,
        intervention_jobs=intervention_jobs,
        running_jobs=running_jobs,
        emergency_stop=is_emergency_stopped(),
    )


@app.post("/api/jobs", response_model=JobResponse, status_code=201)
async def create_job(
    payload: CreateJobRequest,
    db: AsyncSession = Depends(get_db_session),
) -> HunterJob:
    if is_emergency_stopped():
        raise HTTPException(
            status_code=409,
            detail="Emergency stop is active; disable it before creating jobs",
        )
    job = HunterJob(
        job_type=payload.job_type,
        status=TaskStatus.PENDING.value,
        priority=payload.priority,
        config={
            "agent": "market_scanner" if payload.target == "avito" else "china_finder",
            "target": payload.target,
            "action": "search_products",
            "input": {
                "category": payload.category.value,
                "theme": payload.theme or "",
                "keywords": payload.keywords,
            },
        },
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    execute_browser_job.send_with_options(
        args=(str(job.id),),
        priority=payload.priority,
    )
    return job


@app.get("/api/jobs", response_model=list[JobResponse])
async def list_jobs(
    limit: int = 50,
    db: AsyncSession = Depends(get_db_session),
) -> list[HunterJob]:
    stmt = (
        select(HunterJob)
        .order_by(HunterJob.created_at.desc())
        .limit(min(max(limit, 1), 200))
    )
    rows = await db.scalars(stmt)
    return list(rows)


@app.post("/api/jobs/{job_id}/resume", response_model=JobResponse)
async def resume_job(
    job_id: UUID,
    payload: ResumeJobRequest,
    db: AsyncSession = Depends(get_db_session),
) -> HunterJob:
    if is_emergency_stopped():
        raise HTTPException(status_code=409, detail="Emergency stop is active")

    job = await db.get(HunterJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != TaskStatus.NEEDS_HUMAN_INTERVENTION.value:
        raise HTTPException(
            status_code=409,
            detail=f"Job status is {job.status}, expected NEEDS_HUMAN_INTERVENTION",
        )
    session_id = job.config.get("aside_session_id")
    if not session_id:
        raise HTTPException(
            status_code=400, detail="No aside_session_id stored on job"
        )

    settings = BRPHSettings.from_env()
    adapter = AsideCLIAdapter(
        settings.aside_cli,
        emergency_stop_checker=is_emergency_stopped,
    )
    result = await adapter.resume_task(str(job.id), str(session_id), payload.prompt)
    job.status = result.status.value
    job.error = "; ".join(result.errors) if result.errors else None
    if result.status != TaskStatus.NEEDS_HUMAN_INTERVENTION:
        job.finished_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(job)
    return job


@app.post("/api/safety/emergency-stop", response_model=EmergencyStopResponse)
async def toggle_emergency_stop(
    payload: EmergencyStopRequest,
) -> EmergencyStopResponse:
    active = set_emergency_stop(payload.enabled)
    return EmergencyStopResponse(emergency_stop=active)
