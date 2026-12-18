"""Pydantic v2 API schemas for BRPH Dashboard."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from brph.config.settings import ProductCategory


class HealthResponse(BaseModel):
    status: str
    database: str
    redis: str
    emergency_stop: bool


class CategoryRuleResponse(BaseModel):
    category: ProductCategory
    min_margin_percent: Decimal
    require_brand_proof: bool
    theme_label: str = ""


class OverviewResponse(BaseModel):
    total_products: int
    total_suppliers: int
    ready_listings: int
    published_listings: int
    failed_jobs: int
    intervention_jobs: int
    running_jobs: int
    emergency_stop: bool


class CreateJobRequest(BaseModel):
    job_type: str = Field(default="market_scan", min_length=2, max_length=64)
    category: ProductCategory = ProductCategory.SHOES
    theme: str | None = Field(default=None, max_length=128)
    keywords: list[str] = Field(default_factory=list)
    priority: int = Field(default=20, ge=0, le=30)
    target: str = Field(default="avito", pattern="^(avito|1688|taobao)$")


class JobResponse(BaseModel):
    id: UUID
    job_type: str
    status: str
    priority: int
    config: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ResumeJobRequest(BaseModel):
    prompt: str = Field(default="Continue task after human verification", max_length=500)


class EmergencyStopRequest(BaseModel):
    enabled: bool


class EmergencyStopResponse(BaseModel):
    emergency_stop: bool


class MarketProductResponse(BaseModel):
    id: UUID
    brand: str | None
    model: str | None
    category: str
    title: str
    reference_price: Decimal | None
    currency: str
    source: str
    source_url: str
    market_score: Decimal | None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ChinaOfferResponse(BaseModel):
    id: UUID
    market_product_id: UUID
    platform: str
    supplier_id: UUID | None
    source_url: str
    title: str
    price: Decimal
    currency: str
    moq: int
    variants: dict[str, Any]
    last_checked_at: datetime

    model_config = {"from_attributes": True}


class EconomicsSimulateRequest(BaseModel):
    price_cny: Decimal = Field(gt=0)
    exchange_rate: Decimal = Field(gt=0)
    target_selling_price_rub: Decimal = Field(gt=0)
    china_logistics_rub: Decimal = Field(default=Decimal("400"), ge=0)
    international_logistics_rub: Decimal = Field(default=Decimal("1200"), ge=0)
    customs_rub: Decimal = Field(default=Decimal("0"), ge=0)
    other_expenses_rub: Decimal = Field(default=Decimal("0"), ge=0)
    marketplace_fee_percent: Decimal = Field(default=Decimal("5.00"), ge=0, le=50)
    tax_percent: Decimal = Field(default=Decimal("6.00"), ge=0, le=50)
    min_margin_percent: Decimal = Field(default=Decimal("25.00"), ge=0, le=80)


class EconomicsSimulateResponse(BaseModel):
    purchase_cost_rub: Decimal
    total_cost_rub: Decimal
    marketplace_fees_rub: Decimal
    taxes_rub: Decimal
    return_reserve_rub: Decimal
    net_profit_rub: Decimal
    margin_percent: Decimal
    min_selling_price_rub: Decimal
    scenarios: list[dict[str, str]]


class ListingDraftResponse(BaseModel):
    id: UUID
    market_product_id: UUID
    title: str
    description: str
    category: str
    price: Decimal
    currency: str
    validation_status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AvitoListingResponse(BaseModel):
    id: UUID
    market_product_id: UUID
    listing_draft_id: UUID
    source_url: str | None
    external_listing_id: str | None
    status: str
    published_at: datetime | None

    model_config = {"from_attributes": True}


class PublishingBoardResponse(BaseModel):
    drafts: list[ListingDraftResponse]
    listings: list[AvitoListingResponse]


class ComparisonRowResponse(BaseModel):
    product_id: UUID
    title: str
    category: str
    status: str
    avito_url: str
    avito_image: str | None = None
    russia_price_rub: Decimal | None
    china_offer_id: UUID | None
    china_platform: str | None
    china_title: str | None
    china_url: str | None
    china_image: str | None = None
    china_price_cny: Decimal | None
    china_offers_count: int
    best_1688_price_cny: Decimal | None = None
    best_1688_url: str | None = None
    best_taobao_price_cny: Decimal | None = None
    best_taobao_url: str | None = None
    china_cost_rub: Decimal | None
    gross_spread_rub: Decimal | None
    net_profit_rub: Decimal | None
    margin_percent: Decimal | None
