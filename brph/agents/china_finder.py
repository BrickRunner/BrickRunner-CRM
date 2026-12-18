"""China Finder agent for 1688 and Taobao sourcing (Phase 3)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import io
from pathlib import Path
import re
from typing import Any

import httpx
from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from brph.adapters.browser_agent import BrowserAgentAdapter, BrowserTask, TaskStatus
from brph.core.security import (
    canonicalize_marketplace_url,
    sanitize_untrusted_text,
    validate_marketplace_url,
)
from brph.core.state_machine import ProductStatus, transition_status
from brph.db.models import ChinaProduct, MarketListing, MarketProduct, Supplier


_RU_TO_ZH_CATEGORY = {
    "майка": "背心",
    "футболка": "T恤",
    "шорты": "短裤",
    "кроссовки": "跑鞋",
    "куртка": "外套",
    "ветровка": "风衣",
    "рюкзак": "背包",
    "сумка": "包",
}


def _matches_garment_type(product_title: str, offer_title: str) -> bool:
    """Reject obvious wrong garment categories (e.g. pants/jackets when searching for a tank top)."""
    p_low = (product_title or "").lower()
    is_tank_or_tee = ("майк" in p_low or "футболк" in p_low) and "комплект" not in p_low
    if is_tank_or_tee:
        bad_zh = ("长裤", "卫裤", "裤子", "外套", "风衣", "防晒衣", "夹克", "卫衣", "连帽", "皮肤衣")
        if any(tok in offer_title for tok in bad_zh):
            return False
    if "шорт" in p_low and "комплект" not in p_low:
        bad_zh = ("长裤", "卫裤", "外套", "风衣", "夹克", "卫衣")
        if any(tok in offer_title for tok in bad_zh):
            return False
    return True


def build_china_search_query(product: MarketProduct) -> str:
    """Keep Latin brand/model tokens and map Russian garment words to Chinese."""
    raw = " ".join(
        part for part in [product.brand or "", product.model or "", product.title] if part
    )
    latin_tokens = re.findall(r"[A-Za-z0-9%+-]{2,}", raw)
    zh_tokens = [
        zh for ru, zh in _RU_TO_ZH_CATEGORY.items() if ru in raw.lower()
    ]
    tokens = list(dict.fromkeys([*latin_tokens[:4], *zh_tokens[:2]]))
    if tokens:
        return " ".join(tokens)
    return sanitize_untrusted_text(product.title, max_length=120)


class ChinaFinder:
    """Searches 1688 and Taobao via BrowserAgentAdapter and persists offers."""

    def __init__(self, adapter: BrowserAgentAdapter) -> None:
        self.adapter = adapter

    @staticmethod
    async def _download_product_image(
        db: AsyncSession, product: MarketProduct
    ) -> str | None:
        """Download primary Avito image into ./temp for Aside REPL image search."""
        listing = await db.scalar(
            select(MarketListing).where(MarketListing.market_product_id == product.id)
        )
        if not listing or not isinstance(listing.images, list) or not listing.images:
            return None
        try:
            img_url = validate_marketplace_url(str(listing.images[0]))
            temp_dir = Path("temp")
            temp_dir.mkdir(parents=True, exist_ok=True)
            rel_path = f"temp/brph_img_{product.id}.jpg"
            async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
                resp = await client.get(img_url)
                resp.raise_for_status()
                ctype = resp.headers.get("content-type", "")
                if not ctype.startswith("image/") or len(resp.content) > 5 * 1024 * 1024:
                    return None
                im = Image.open(io.BytesIO(resp.content)).convert("RGB")
                # Ensure >= 400px so 1688/Taobao image search never rejects tiny thumbnails
                min_side = min(im.size)
                if min_side < 400:
                    scale = 400 / max(1, min_side)
                    im = im.resize(
                        (int(im.width * scale), int(im.height * scale)),
                        Image.Resampling.LANCZOS,
                    )
                im.save(rel_path, format="JPEG", quality=92)
            return rel_path
        except Exception:
            return None

    async def find_for_product(
        self,
        db: AsyncSession,
        product: MarketProduct,
        *,
        platforms: tuple[str, ...] = ("1688", "taobao"),
        clear_existing: bool = False,
    ) -> tuple[TaskStatus, list[ChinaProduct], str | None]:
        """Search Chinese marketplaces (image-first, text fallback) and persist offers."""
        current = ProductStatus(product.status)
        if current == ProductStatus.DUPLICATE_CHECKED:
            product.status = transition_status(
                current, ProductStatus.SUPPLIER_SEARCH
            ).value
            await db.commit()

        if clear_existing:
            await db.execute(
                delete(ChinaProduct).where(ChinaProduct.market_product_id == product.id)
            )
            await db.commit()

        image_path = await self._download_product_image(db, product)
        all_offers: list[ChinaProduct] = []
        last_session: str | None = None
        saw_intervention = False
        query = build_china_search_query(product)

        try:
            for platform in platforms:
                task_input: dict[str, Any] = {
                    "query": sanitize_untrusted_text(query, max_length=200),
                    "category": product.category,
                    "max_results": 30,
                }
                if image_path:
                    task_input["image_path"] = image_path
                task = BrowserTask(
                    agent="china_finder",
                    target=platform,
                    action="search_suppliers",
                    input=task_input,
                )
                res = await self.adapter.run_task(task)
                if res.session_id:
                    last_session = res.session_id
                if res.status == TaskStatus.NEEDS_HUMAN_INTERVENTION:
                    saw_intervention = True
                    continue
                if res.status != TaskStatus.COMPLETED:
                    continue

                raw_offers = res.result.get("offers", [])
                if isinstance(raw_offers, list):
                    saved = await self.ingest_offers(
                        db, product=product, platform=platform, raw_offers=raw_offers
                    )
                    all_offers.extend(saved)
        finally:
            if image_path:
                Path(image_path).unlink(missing_ok=True)

        if all_offers and ProductStatus(product.status) == ProductStatus.SUPPLIER_SEARCH:
            product.status = transition_status(
                ProductStatus.SUPPLIER_SEARCH, ProductStatus.SUPPLIER_FOUND
            ).value
            await db.commit()

        if not all_offers and saw_intervention:
            return TaskStatus.NEEDS_HUMAN_INTERVENTION, all_offers, last_session

        return TaskStatus.COMPLETED, all_offers, last_session

    async def ingest_offers(
        self,
        db: AsyncSession,
        *,
        product: MarketProduct,
        platform: str,
        raw_offers: list[dict[str, Any]],
    ) -> list[ChinaProduct]:
        """Validate, deduplicate, and store 1688/Taobao offers without fabricating fields."""
        saved_offers: list[ChinaProduct] = []

        for offer in raw_offers:
            url = canonicalize_marketplace_url(str(offer.get("source_url", "")))
            existing = await db.scalar(
                select(ChinaProduct).where(ChinaProduct.source_url == url)
            )
            if existing:
                continue

            title = sanitize_untrusted_text(str(offer.get("title", "")), max_length=500)
            if not title or not _matches_garment_type(product.title, title):
                continue

            price = Decimal(str(offer.get("price", "0")))
            if price <= 0:
                continue

            supplier_id = None
            supplier_url_raw = offer.get("supplier_url")
            supplier_name = sanitize_untrusted_text(
                str(offer.get("supplier_name", "")), max_length=240
            )
            if isinstance(supplier_url_raw, str) and supplier_url_raw.strip():
                supplier_url = canonicalize_marketplace_url(supplier_url_raw)
                supplier = await db.scalar(
                    select(Supplier).where(Supplier.source_url == supplier_url)
                )
                if not supplier:
                    rating_raw = offer.get("supplier_rating")
                    reviews_raw = offer.get("supplier_review_count")
                    supplier = Supplier(
                        platform=platform,
                        name=supplier_name or "Unknown Supplier",
                        source_url=supplier_url,
                        rating=Decimal(str(rating_raw)) if rating_raw is not None else None,
                        review_count=int(reviews_raw) if reviews_raw is not None else None,
                        verification_status="UNKNOWN",
                        evidence=dict(offer.get("supplier_evidence") or {}),
                    )
                    db.add(supplier)
                    await db.flush()
                supplier_id = supplier.id

            images = [
                validate_marketplace_url(str(img))
                for img in (offer.get("images") or [])
                if isinstance(img, str) and img.strip()
            ]
            variants = offer.get("variants") if isinstance(offer.get("variants"), dict) else {}

            cp = ChinaProduct(
                market_product_id=product.id,
                platform=platform,
                supplier_id=supplier_id,
                source_url=url,
                title=title,
                price=price,
                currency=str(offer.get("currency", "CNY"))[:8],
                moq=max(1, int(offer.get("moq", 1))),
                variants=variants,
                images=images,
                last_checked_at=datetime.now(timezone.utc),
            )
            db.add(cp)
            await db.flush()
            saved_offers.append(cp)

        await db.commit()
        return saved_offers
