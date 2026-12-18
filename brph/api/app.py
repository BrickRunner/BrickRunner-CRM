"""FastAPI application for BRPH localhost CRM Dashboard."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from brph.adapters.browser_agent import AsideCLIAdapter, TaskStatus
from brph.api.schemas import (
    AvitoListingResponse,
    CategoryRuleResponse,
    ChinaOfferResponse,
    ComparisonRowResponse,
    CreateJobRequest,
    EconomicsSimulateRequest,
    EconomicsSimulateResponse,
    EmergencyStopRequest,
    EmergencyStopResponse,
    HealthResponse,
    JobResponse,
    ListingDraftResponse,
    MarketProductResponse,
    OverviewResponse,
    PublishingBoardResponse,
    ResumeJobRequest,
)
from brph.config.settings import BRPHSettings
from brph.db.models import (
    AvitoListing,
    ChinaProduct,
    HunterJob,
    ListingDraft,
    MarketListing,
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


@app.get("/api/products", response_model=list[MarketProductResponse])
async def list_products(
    category: str | None = None,
    status: str | None = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db_session),
) -> list[MarketProduct]:
    stmt = select(MarketProduct).order_by(MarketProduct.created_at.desc())
    if category:
        stmt = stmt.where(MarketProduct.category == category)
    if status:
        stmt = stmt.where(MarketProduct.status == status)
    stmt = stmt.limit(min(max(limit, 1), 200))
    return list(await db.scalars(stmt))


@app.get("/api/sourcing", response_model=list[ChinaOfferResponse])
async def list_sourcing(
    platform: str | None = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db_session),
) -> list[ChinaProduct]:
    stmt = select(ChinaProduct).order_by(ChinaProduct.last_checked_at.desc())
    if platform:
        stmt = stmt.where(ChinaProduct.platform == platform)
    stmt = stmt.limit(min(max(limit, 1), 200))
    return list(await db.scalars(stmt))


@app.post("/api/economics/simulate", response_model=EconomicsSimulateResponse)
async def simulate_economics(
    payload: EconomicsSimulateRequest,
) -> EconomicsSimulateResponse:
    from brph.services.profit_engine import CostInputs, ProfitEngine

    inputs = CostInputs(
        price_cny=payload.price_cny,
        exchange_rate=payload.exchange_rate,
        target_selling_price_rub=payload.target_selling_price_rub,
        china_logistics_rub=payload.china_logistics_rub,
        international_logistics_rub=payload.international_logistics_rub,
        customs_rub=payload.customs_rub,
        other_expenses_rub=payload.other_expenses_rub,
        marketplace_fee_percent=payload.marketplace_fee_percent,
        tax_percent=payload.tax_percent,
    )
    breakdown = ProfitEngine.calculate(
        inputs, min_margin_percent=payload.min_margin_percent
    )
    scenarios = ProfitEngine.scenario_analysis(
        inputs, min_margin_percent=payload.min_margin_percent
    )
    return EconomicsSimulateResponse(
        purchase_cost_rub=breakdown.purchase_cost_rub,
        total_cost_rub=breakdown.total_cost_rub,
        marketplace_fees_rub=breakdown.marketplace_fees_rub,
        taxes_rub=breakdown.taxes_rub,
        return_reserve_rub=breakdown.return_reserve_rub,
        net_profit_rub=breakdown.net_profit_rub,
        margin_percent=breakdown.margin_percent,
        min_selling_price_rub=breakdown.min_selling_price_rub,
        scenarios=scenarios,
    )


@app.get("/api/publishing", response_model=PublishingBoardResponse)
async def list_publishing(
    db: AsyncSession = Depends(get_db_session),
) -> PublishingBoardResponse:
    drafts = list(
        await db.scalars(
            select(ListingDraft).order_by(ListingDraft.created_at.desc()).limit(50)
        )
    )
    listings = list(
        await db.scalars(
            select(AvitoListing).order_by(AvitoListing.published_at.desc()).limit(50)
        )
    )
    return PublishingBoardResponse(drafts=drafts, listings=listings)


@app.post("/api/products/{product_id}/publish")
async def publish_product_listing(
    product_id: UUID,
    dry_run: bool = True,
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    from brph.agents.publishing import AvitoPublisher
    from brph.services.shop_integration import ShopIntegrationService

    product = await db.get(MarketProduct, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    draft = await db.scalar(
        select(ListingDraft)
        .where(ListingDraft.market_product_id == product.id)
        .order_by(ListingDraft.created_at.desc())
    )
    if not draft:
        raise HTTPException(status_code=404, detail="ListingDraft not found")

    try:
        listing = await AvitoPublisher().publish(db, product, draft, dry_run=dry_run)
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    shop_payload = await ShopIntegrationService.build_sync_payload(db, product)
    return {
        "listing_id": str(listing.id),
        "status": listing.status,
        "source_url": listing.source_url,
        "shop_sync": shop_payload.to_dict(),
    }


@app.get("/api/analytics")
async def get_analytics(db: AsyncSession = Depends(get_db_session)) -> dict[str, object]:
    from brph.services.analytics import AnalyticsEngine

    return await AnalyticsEngine.summarize(db)


def _pick_best_offer(
    product: MarketProduct, offers: list[ChinaProduct]
) -> ChinaProduct | None:
    """Prefer offers matching product brand/model tokens, then lowest price >= 10 CNY."""
    if not offers:
        return None
    real_offers = [o for o in offers if o.price >= Decimal("10.00")] or offers
    import re

    tokens = [
        t.lower()
        for t in re.findall(r"[A-Za-z0-9]{3,}", f"{product.brand or ''} {product.model or ''} {product.title}")
    ]
    if tokens:
        matched = [
            o
            for o in real_offers
            if any(tok in o.title.lower() for tok in tokens)
        ]
        if matched:
            return min(matched, key=lambda o: o.price)
    return min(real_offers, key=lambda o: o.price)


@app.post("/api/products/{product_id}/analyze")
async def analyze_product_full_workflow(
    product_id: UUID,
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    """Run ChinaFinder (1688/Taobao) + Vision + Supplier + BrickRunner cost formula."""
    from brph.agents.china_finder import ChinaFinder
    from brph.adapters.browser_agent import TaskStatus, build_browser_adapter
    from brph.services.pipeline import ProductOrchestrator

    if is_emergency_stopped():
        raise HTTPException(status_code=409, detail="Emergency stop is active")

    product = await db.get(MarketProduct, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    settings = BRPHSettings.from_env()
    adapter = build_browser_adapter(
        settings.aside_cli,
        emergency_stop_checker=is_emergency_stopped,
    )
    status, offers, _ = await ChinaFinder(adapter).find_for_product(
        db, product, platforms=("taobao", "1688"), clear_existing=True
    )
    if status == TaskStatus.NEEDS_HUMAN_INTERVENTION:
        return {
            "status": TaskStatus.NEEDS_HUMAN_INTERVENTION.value,
            "message": "1688/Taobao требует вход или капчу в браузере Aside. Авторизуйся и повтори.",
            "offers_found": len(offers),
        }
    if not offers:
        return {
            "status": status.value,
            "message": "Предложения в Китае не найдены",
            "offers_found": 0,
        }

    best_offer = _pick_best_offer(product, offers)
    assert best_offer is not None
    supplier = (
        await db.get(Supplier, best_offer.supplier_id)
        if best_offer.supplier_id
        else None
    )
    eval_res = await ProductOrchestrator.evaluate_candidate(
        db,
        product,
        best_offer,
        exchange_rate_cny_rub=Decimal("13.00"),
        target_selling_price_rub=product.reference_price or Decimal("3000.00"),
        supplier=supplier,
    )
    return {
        "status": "completed",
        "offers_found": len(offers),
        "best_offer_cny": str(best_offer.price),
        "best_offer_url": best_offer.source_url,
        "evaluation": eval_res,
    }


@app.get("/api/comparison", response_model=list[ComparisonRowResponse])
async def get_comparison_table(
    limit: int = 50,
    db: AsyncSession = Depends(get_db_session),
) -> list[ComparisonRowResponse]:
    """Return unified Russia (Avito) vs China (1688/Taobao) unit-economics table."""
    from brph.services.profit_engine import ProfitEngine

    products = list(
        await db.scalars(
            select(MarketProduct)
            .order_by(MarketProduct.created_at.desc())
            .limit(min(max(limit, 1), 200))
        )
    )
    rows: list[ComparisonRowResponse] = []
    for p in products:
        listing = await db.scalar(
            select(MarketListing).where(MarketListing.market_product_id == p.id)
        )
        avito_img = (
            listing.images[0]
            if (listing and isinstance(listing.images, list) and listing.images)
            else None
        )
        offers = list(
            await db.scalars(
                select(ChinaProduct)
                .where(ChinaProduct.market_product_id == p.id)
                .order_by(ChinaProduct.price.asc())
            )
        )
        real_offers = [o for o in offers if o.price >= Decimal("10.00")]
        best = _pick_best_offer(p, offers)
        offers_1688 = [o for o in real_offers if o.platform == "1688"] or [
            o for o in offers if o.platform == "1688"
        ]
        offers_taobao = [o for o in real_offers if o.platform == "taobao"] or [
            o for o in offers if o.platform == "taobao"
        ]
        best_1688 = offers_1688[0] if offers_1688 else None
        best_taobao = offers_taobao[0] if offers_taobao else None
        china_img = (
            best.images[0]
            if (best and isinstance(best.images, list) and best.images)
            else None
        )

        china_cost = None
        gross_spread = None
        net_profit = None
        margin_pct = None
        if best is not None and p.reference_price and p.reference_price > 0:
            breakdown = ProfitEngine.calculate_brickrunner_china_formula(
                price_cny=best.price,
                target_selling_price_rub=p.reference_price,
            )
            china_cost = breakdown.total_cost_rub
            gross_spread = (p.reference_price - china_cost).quantize(Decimal("0.01"))
            net_profit = breakdown.net_profit_rub
            margin_pct = breakdown.margin_percent

        rows.append(
            ComparisonRowResponse(
                product_id=p.id,
                title=p.title,
                category=p.category,
                status=p.status,
                avito_url=p.source_url,
                avito_image=avito_img,
                russia_price_rub=p.reference_price,
                china_offer_id=best.id if best else None,
                china_platform=best.platform if best else None,
                china_title=best.title if best else None,
                china_url=best.source_url if best else None,
                china_image=china_img,
                china_price_cny=best.price if best else None,
                china_offers_count=len(offers),
                best_1688_price_cny=best_1688.price if best_1688 else None,
                best_1688_url=best_1688.source_url if best_1688 else None,
                best_taobao_price_cny=best_taobao.price if best_taobao else None,
                best_taobao_url=best_taobao.source_url if best_taobao else None,
                china_cost_rub=china_cost,
                gross_spread_rub=gross_spread,
                net_profit_rub=net_profit,
                margin_percent=margin_pct,
            )
        )
    return rows


@app.delete("/api/products/{product_id}")
async def delete_product(
    product_id: UUID,
    db: AsyncSession = Depends(get_db_session),
) -> dict[str, bool]:
    product = await db.get(MarketProduct, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    await db.delete(product)
    await db.commit()
    return {"deleted": True}
