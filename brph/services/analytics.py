"""Sales & discovery analytics engine (Phase 7)."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brph.db.models import MarketProduct, ProductCost


class AnalyticsEngine:
    """Computes category metrics, status funnel, and optimization hints."""

    @staticmethod
    async def summarize(db: AsyncSession) -> dict[str, Any]:
        products = list(await db.scalars(select(MarketProduct)))
        costs = list(await db.scalars(select(ProductCost)))

        by_category = Counter(p.category for p in products)
        by_status = Counter(p.status for p in products)

        avg_margin = Decimal("0.00")
        if costs:
            avg_margin = (
                sum((c.margin for c in costs), Decimal("0.00")) / Decimal(len(costs))
            ).quantize(Decimal("0.01"))

        top_category = by_category.most_common(1)[0][0] if by_category else None
        return {
            "total_products": len(products),
            "by_category": dict(by_category),
            "by_status": dict(by_status),
            "cost_calculations": len(costs),
            "average_margin_percent": str(avg_margin),
            "top_category": top_category,
        }
