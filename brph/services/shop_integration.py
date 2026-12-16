"""Integration layer between BRPH and BrickRunner-Shop (Section 8)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brph.db.models import AvitoListing, ChinaProduct, MarketProduct, ProductCost


@dataclass(frozen=True)
class ShopCatalogPayload:
    """Payload exported to BrickRunner-Shop without mutating financial balances."""

    product_id: str
    title: str
    category: str
    brand: str | None
    model: str | None
    price_rub: str
    variants: dict[str, Any]
    avito_url: str | None
    planned_cost_rub: str | None
    currency: str
    locked_exchange_rate: str | None
    supplier_source: str | None
    stock_status: str
    listing_status: str
    lead_time_days: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ShopIntegrationService:
    """Prepares catalog & planned-economics sync payloads for BrickRunner-Shop."""

    @staticmethod
    async def build_sync_payload(
        db: AsyncSession,
        product: MarketProduct,
        *,
        lead_time_days: int = 14,
    ) -> ShopCatalogPayload:
        listing = await db.scalar(
            select(AvitoListing)
            .where(AvitoListing.market_product_id == product.id)
            .order_by(AvitoListing.published_at.desc())
        )
        china_offer = await db.scalar(
            select(ChinaProduct).where(ChinaProduct.market_product_id == product.id)
        )
        cost: ProductCost | None = None
        if china_offer:
            cost = await db.scalar(
                select(ProductCost)
                .where(ProductCost.china_product_id == china_offer.id)
                .order_by(ProductCost.calculated_at.desc())
            )

        selling_price = (
            cost.target_price
            if cost is not None
            else (product.reference_price or Decimal("0.00"))
        )
        return ShopCatalogPayload(
            product_id=str(product.id),
            title=product.title,
            category=product.category,
            brand=product.brand,
            model=product.model,
            price_rub=str(selling_price),
            variants=china_offer.variants if china_offer else {},
            avito_url=listing.source_url if listing else None,
            planned_cost_rub=str(cost.total_cost) if cost else None,
            currency="RUB",
            locked_exchange_rate=str(cost.exchange_rate) if cost else None,
            supplier_source=china_offer.source_url if china_offer else None,
            stock_status="on_order",
            listing_status=listing.status if listing else "NOT_PUBLISHED",
            lead_time_days=lead_time_days,
        )
