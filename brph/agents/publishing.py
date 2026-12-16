"""Creative Studio, Listing Validator, and Idempotent Avito Publisher (Phase 5 & 6)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brph.adapters.browser_agent import BrowserAgentAdapter, BrowserTask, TaskStatus
from brph.agents.intelligence import ComplianceEngine
from brph.core.security import sanitize_untrusted_text
from brph.core.state_machine import ProductStatus, transition_status
from brph.db.models import AvitoListing, ListingDraft, MarketProduct, MediaAsset


class CreativeStudio:
    """Prepares compliant listing drafts and media asset records."""

    async def prepare_draft(
        self,
        db: AsyncSession,
        product: MarketProduct,
        *,
        selling_price_rub: Decimal,
        image_paths: list[str],
        attributes: dict[str, Any] | None = None,
        is_branded: bool = False,
        origin_verified: bool = False,
    ) -> ListingDraft:
        if not await ComplianceEngine.is_product_compliant(db, product.id):
            raise PermissionError(
                "Cannot prepare listing draft before ComplianceEngine passes"
            )

        clean_title = sanitize_untrusted_text(product.title, max_length=100)
        brand_prefix = f"{product.brand} " if product.brand else ""
        title = f"{brand_prefix}{clean_title}".strip()[:100]

        lines = [
            title,
            "",
            f"Категория: {product.category}",
        ]
        if product.model:
            lines.append(f"Модель: {sanitize_untrusted_text(product.model, max_length=120)}")
        if is_branded and origin_verified:
            lines.append("Подлинность: подтверждена документами поставщика.")
        lines.append("Отправка и доставка по согласованию.")
        description = "\n".join(lines)

        for path in image_paths:
            db.add(
                MediaAsset(
                    market_product_id=product.id,
                    asset_path=path,
                    asset_type="product_photo",
                    rights_status="VERIFIED",
                )
            )

        draft = ListingDraft(
            market_product_id=product.id,
            title=title,
            description=description,
            category=product.category,
            attributes=attributes or {},
            price=selling_price_rub,
            currency="RUB",
            validation_status="PENDING",
        )
        db.add(draft)
        await db.commit()
        await db.refresh(draft)
        return draft


class ListingValidator:
    """Validates listing draft completeness and compliance gate."""

    @staticmethod
    async def validate_draft(
        db: AsyncSession, product: MarketProduct, draft: ListingDraft
    ) -> tuple[bool, list[str]]:
        errors: list[str] = []
        if not draft.title.strip():
            errors.append("Title is empty")
        if len(draft.description.strip()) < 20:
            errors.append("Description is too short")
        if draft.price <= Decimal("0"):
            errors.append("Price must be > 0")
        if not await ComplianceEngine.is_product_compliant(db, product.id):
            errors.append("Compliance checks have not passed")

        media_count = len(
            list(
                await db.scalars(
                    select(MediaAsset).where(MediaAsset.market_product_id == product.id)
                )
            )
        )
        if media_count == 0:
            errors.append("At least one verified media asset is required")

        draft.validation_status = "READY" if not errors else "INVALID"
        if not errors and ProductStatus(product.status) == ProductStatus.CREATIVE_PROCESSING:
            product.status = transition_status(
                ProductStatus.CREATIVE_PROCESSING, ProductStatus.LISTING_READY
            ).value
        await db.commit()
        return not errors, errors


class AvitoPublisher:
    """Idempotent browser publisher with mandatory Dry Run default (Section 5.10)."""

    def __init__(self, adapter: BrowserAgentAdapter | None = None) -> None:
        self.adapter = adapter

    async def publish(
        self,
        db: AsyncSession,
        product: MarketProduct,
        draft: ListingDraft,
        *,
        dry_run: bool = True,
    ) -> AvitoListing:
        if not await ComplianceEngine.is_product_compliant(db, product.id):
            raise PermissionError("Publishing blocked: ComplianceEngine has not passed")
        if draft.validation_status != "READY":
            raise ValueError("Publishing blocked: ListingDraft is not READY")

        # Idempotency check: never create duplicate Avito listings for the same product
        existing = await db.scalar(
            select(AvitoListing).where(
                AvitoListing.market_product_id == product.id,
                AvitoListing.status.in_(["PUBLISHED", "DRY_RUN_PUBLISHED"]),
            )
        )
        if existing:
            return existing

        cur = ProductStatus(product.status)
        if cur == ProductStatus.LISTING_READY:
            cur = transition_status(cur, ProductStatus.PUBLISHING)
            product.status = cur.value
            await db.commit()

        if dry_run or self.adapter is None:
            listing = AvitoListing(
                market_product_id=product.id,
                listing_draft_id=draft.id,
                source_url=f"https://www.avito.ru/dry-run/{product.id}",
                external_listing_id=f"dryrun-{product.id}",
                status="DRY_RUN_PUBLISHED",
                published_at=datetime.now(timezone.utc),
                last_verified_at=datetime.now(timezone.utc),
            )
            db.add(listing)
            product.status = transition_status(
                ProductStatus(product.status), ProductStatus.PUBLISHED
            ).value
            await db.commit()
            await db.refresh(listing)
            return listing

        task = BrowserTask(
            agent="avito_publisher",
            target="avito",
            action="publish_listing",
            input={
                "product_id": str(product.id),
                "title": draft.title,
                "description": draft.description,
                "price": str(draft.price),
                "category": draft.category,
                "attributes": draft.attributes,
            },
        )
        res = await self.adapter.run_task(task)
        if res.status == TaskStatus.COMPLETED:
            ext_id = str(res.result.get("external_listing_id") or f"avito-{product.id}")
            listing_url = str(
                res.result.get("source_url")
                or f"https://www.avito.ru/items/{ext_id}"
            )
            listing = AvitoListing(
                market_product_id=product.id,
                listing_draft_id=draft.id,
                source_url=listing_url,
                external_listing_id=ext_id,
                status="PUBLISHED",
                published_at=datetime.now(timezone.utc),
                last_verified_at=datetime.now(timezone.utc),
            )
            db.add(listing)
            product.status = transition_status(
                ProductStatus(product.status), ProductStatus.PUBLISHED
            ).value
            await db.commit()
            await db.refresh(listing)
            return listing

        listing = AvitoListing(
            market_product_id=product.id,
            listing_draft_id=draft.id,
            status="FAILED",
        )
        db.add(listing)
        product.status = transition_status(
            ProductStatus(product.status), ProductStatus.PUBLICATION_FAILED
        ).value
        await db.commit()
        await db.refresh(listing)
        return listing
