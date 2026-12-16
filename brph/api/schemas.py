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
