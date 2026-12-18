"""Market Scanner agent for Avito product discovery and deduplication (Phase 2)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brph.adapters.browser_agent import BrowserAgentAdapter, BrowserTask, TaskStatus
from brph.config.settings import ProductCategory
from brph.core.security import (
    canonicalize_marketplace_url,
    sanitize_untrusted_text,
    validate_marketplace_url,
)
from brph.core.state_machine import ProductStatus, transition_status
from brph.db.models import MarketListing, MarketProduct


@dataclass(frozen=True)
class ObservedListing:
    """Normalized Avito observation."""

    title: str
    source_url: str
    price: Decimal
    brand: str | None = None
    model: str | None = None
    description: str | None = None
    location: str | None = None
    images: list[str] | None = None
    observed_listing_count: int = 1
    market_opportunity: Decimal = Decimal("50.00")


def normalize_text_token(value: str | None) -> str:
    """Normalize brand/model string for deduplication."""
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def _matches_keywords(title: str, keywords: list[str]) -> bool:
    """Require all significant tokens of at least one keyword phrase to appear in title."""
    if not keywords:
        return True
    title_low = title.lower()
    for phrase in keywords:
        tokens = [t.lower() for t in re.split(r"\s+", phrase.strip()) if len(t) >= 3]
        if not tokens:
            continue
        all_hit = True
        for tok in tokens:
            # Allow simple Russian inflection by checking 4-char stem for Cyrillic words >= 5 chars
            stem = tok[:4] if (len(tok) >= 5 and re.search(r"[а-яё]", tok)) else tok
            if stem not in title_low:
                all_hit = False
                break
        if all_hit:
            return True
    return False


class MarketScanner:
    """Discovers and deduplicates Avito product candidates via BrowserAgentAdapter."""

    def __init__(self, adapter: BrowserAgentAdapter) -> None:
        self.adapter = adapter

    async def scan(
        self,
        db: AsyncSession,
        *,
        category: ProductCategory,
        keywords: list[str],
        theme: str = "",
        max_results: int = 30,
    ) -> tuple[TaskStatus, list[MarketProduct], str | None]:
        """Run Avito search via browser adapter and persist deduplicated candidates."""
        task = BrowserTask(
            agent="market_scanner",
            target="avito",
            action="search_products",
            input={
                "category": category.value,
                "theme": sanitize_untrusted_text(theme, max_length=128),
                "keywords": [sanitize_untrusted_text(k, max_length=64) for k in keywords],
                "max_results": max_results,
            },
        )
        res = await self.adapter.run_task(task)
        if res.status != TaskStatus.COMPLETED:
            return res.status, [], res.session_id

        raw_items = res.result.get("items", [])
        if not isinstance(raw_items, list):
            return TaskStatus.COMPLETED, [], res.session_id

        saved = await self.ingest_observations(
            db, category=category, raw_items=raw_items, keywords=keywords
        )
        return TaskStatus.COMPLETED, saved, res.session_id

    async def ingest_observations(
        self,
        db: AsyncSession,
        *,
        category: ProductCategory,
        raw_items: list[dict[str, Any]],
        keywords: list[str] | None = None,
    ) -> list[MarketProduct]:
        """Validate, normalize, deduplicate, and store observed Avito items."""
        saved_products: list[MarketProduct] = []

        for item in raw_items:
            url = canonicalize_marketplace_url(str(item.get("source_url", "")))
            title = sanitize_untrusted_text(str(item.get("title", "")), max_length=500)
            if not title:
                continue

            if keywords and not _matches_keywords(title, keywords):
                continue

            price = Decimal(str(item.get("price", "0")))
            if price <= 0:
                continue

            brand = sanitize_untrusted_text(item.get("brand", ""), max_length=120) or None
            model = sanitize_untrusted_text(item.get("model", ""), max_length=240) or None
            description = (
                sanitize_untrusted_text(item.get("description", ""), max_length=3000)
                or None
            )
            location = (
                sanitize_untrusted_text(item.get("location", ""), max_length=240) or None
            )
            images = [
                validate_marketplace_url(str(img))
                for img in (item.get("images") or [])
                if isinstance(img, str) and img.strip()
            ]
            score = Decimal(str(item.get("market_opportunity", "50.00")))

            # Deduplicate by source_url first
            existing_listing = await db.scalar(
                select(MarketListing).where(MarketListing.source_url == url)
            )
            if existing_listing:
                continue

            # Deduplicate product by source_url or normalized (brand, model, category)
            product = await db.scalar(
                select(MarketProduct).where(MarketProduct.source_url == url)
            )
            if not product and brand and model:
                candidates = list(
                    await db.scalars(
                        select(MarketProduct).where(
                            MarketProduct.category == category.value
                        )
                    )
                )
                target_key = (normalize_text_token(brand), normalize_text_token(model))
                for cand in candidates:
                    if (
                        normalize_text_token(cand.brand),
                        normalize_text_token(cand.model),
                    ) == target_key:
                        product = cand
                        break

            if not product:
                status = transition_status(
                    ProductStatus.DISCOVERED, ProductStatus.NORMALIZED
                )
                status = transition_status(status, ProductStatus.DUPLICATE_CHECKED)
                product = MarketProduct(
                    brand=brand,
                    model=model,
                    category=category.value,
                    title=title,
                    description=description,
                    reference_price=price,
                    currency="RUB",
                    source="avito",
                    source_url=url,
                    market_score=score,
                    status=status.value,
                )
                db.add(product)
                await db.flush()
                saved_products.append(product)

            listing = MarketListing(
                market_product_id=product.id,
                source_url=url,
                title=title,
                price=price,
                currency="RUB",
                location=location,
                images=images,
            )
            db.add(listing)

        await db.commit()
        return saved_products
