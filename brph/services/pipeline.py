"""End-to-end Product Orchestrator coordinating Phase 2 through Phase 6."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from brph.agents.intelligence import (
    ComplianceEngine,
    ComplianceStatus,
    DecisionEngine,
    DecisionInputs,
    SupplierChecker,
    VisionMatcher,
)
from brph.agents.publishing import AvitoPublisher, CreativeStudio, ListingValidator
from brph.config.settings import BRPHSettings, ProductCategory
from brph.core.state_machine import ProductStatus, transition_status
from brph.db.models import (
    ChinaProduct,
    ExchangeRate,
    MarketProduct,
    ProductCost,
    Supplier,
)
from brph.services.profit_engine import CostInputs, ProfitEngine


class ProductOrchestrator:
    """Runs evaluation, compliance, creative prep, and safe publishing for a product."""

    @staticmethod
    async def evaluate_candidate(
        db: AsyncSession,
        product: MarketProduct,
        china_offer: ChinaProduct,
        *,
        exchange_rate_cny_rub: Decimal,
        target_selling_price_rub: Decimal,
        china_logistics_rub: Decimal = Decimal("400.00"),
        international_logistics_rub: Decimal = Decimal("1200.00"),
        visual_similarity: Decimal = Decimal("0.92"),
        model_match: bool = True,
        color_match: bool = True,
        construction_match: bool = True,
        is_branded: bool = False,
        has_origin_proof: bool = True,
        has_image_rights: bool = True,
        attributes_verified: bool = True,
        fulfillment_possible: bool = True,
        supplier: Supplier | None = None,
    ) -> dict[str, Any]:
        settings = BRPHSettings.from_env()
        cat = ProductCategory(product.category)
        rule = settings.category_rules[cat]

        # 1. Vision Matcher
        matcher = VisionMatcher()
        match = await matcher.persist_match(
            db,
            product,
            china_offer,
            visual_similarity=visual_similarity,
            model_match=model_match,
            color_match=color_match,
            construction_match=construction_match,
        )

        # 2. Supplier Checker
        if supplier is not None:
            if ProductStatus(product.status) == ProductStatus.MATCHED:
                product.status = transition_status(
                    ProductStatus.MATCHED, ProductStatus.SUPPLIER_VERIFICATION
                ).value
            SupplierChecker.verify_supplier(
                supplier,
                category=cat,
                is_branded=is_branded,
                has_origin_proof=has_origin_proof,
            )
            await db.commit()
        elif ProductStatus(product.status) == ProductStatus.MATCHED:
            product.status = transition_status(
                ProductStatus.MATCHED, ProductStatus.SUPPLIER_VERIFICATION
            ).value
            await db.commit()

        # 3. Profit Engine (BrickRunner formula: 13 * price + 4 * price + 20)
        now = datetime.now(timezone.utc)
        locked_rate = Decimal("13.0000")
        db.add(
            ExchangeRate(
                base_currency="CNY",
                quote_currency="RUB",
                rate=locked_rate,
                source="brph_brickrunner_formula",
                observed_at=now,
            )
        )
        formula_logistics = (china_offer.price * Decimal("4") + Decimal("20")).quantize(
            Decimal("0.01")
        )
        cost_inputs = CostInputs(
            price_cny=china_offer.price,
            exchange_rate=locked_rate,
            target_selling_price_rub=target_selling_price_rub,
            china_logistics_rub=Decimal("0.00"),
            international_logistics_rub=formula_logistics,
        )
        breakdown = ProfitEngine.calculate(
            cost_inputs, min_margin_percent=rule.min_margin_percent
        )
        cost_row = ProductCost(
            china_product_id=china_offer.id,
            purchase_price=china_offer.price,
            currency="CNY",
            exchange_rate=locked_rate,
            exchange_rate_timestamp=now,
            logistics=formula_logistics,
            customs=Decimal("0.00"),
            fees=breakdown.marketplace_fees_rub,
            taxes=breakdown.taxes_rub,
            other_costs=breakdown.return_reserve_rub,
            total_cost=breakdown.total_cost_rub,
            target_price=target_selling_price_rub,
            expected_profit=breakdown.net_profit_rub,
            margin=breakdown.margin_percent,
        )
        db.add(cost_row)
        if ProductStatus(product.status) == ProductStatus.SUPPLIER_VERIFICATION:
            product.status = transition_status(
                ProductStatus.SUPPLIER_VERIFICATION, ProductStatus.COST_CALCULATION
            ).value
        await db.commit()

        # 4. Decision Engine
        profit_score = min(
            Decimal("100.00"),
            max(Decimal("0.00"), breakdown.margin_percent * Decimal("2.5")),
        )
        supplier_score = (
            Decimal("90.00")
            if (supplier and supplier.verification_status == "VERIFIED")
            else Decimal("40.00")
            if (supplier and supplier.verification_status == "BLOCKED")
            else Decimal("75.00")
        )
        decision = await DecisionEngine().evaluate_product(
            db,
            product,
            DecisionInputs(
                demand_score=product.market_score or Decimal("75.00"),
                profitability_score=profit_score,
                competition_score=Decimal("75.00"),
                supplier_score=supplier_score,
                match_score=(visual_similarity * Decimal("100")).quantize(
                    Decimal("0.01")
                ),
                logistics_score=Decimal("80.00"),
            ),
        )

        # 5. Compliance Engine (only if approved or review_required)
        compliance_status = ComplianceStatus.UNKNOWN
        if ProductStatus(product.status) in {
            ProductStatus.APPROVED,
            ProductStatus.REVIEW_REQUIRED,
        }:
            compliance_status = await ComplianceEngine().run_gate(
                db,
                product,
                is_branded=is_branded,
                has_origin_proof=has_origin_proof,
                has_image_rights=has_image_rights,
                attributes_verified=attributes_verified,
                fulfillment_possible=fulfillment_possible,
            )

        return {
            "product_status": product.status,
            "match_decision": match.decision,
            "margin_percent": str(breakdown.margin_percent),
            "net_profit_rub": str(breakdown.net_profit_rub),
            "commercial_score": str(decision.commercial_score),
            "decision": decision.decision,
            "compliance_status": compliance_status.value,
        }

    @staticmethod
    async def prepare_and_publish(
        db: AsyncSession,
        product: MarketProduct,
        *,
        selling_price_rub: Decimal,
        image_paths: list[str],
        is_branded: bool = False,
        origin_verified: bool = False,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        studio = CreativeStudio()
        draft = await studio.prepare_draft(
            db,
            product,
            selling_price_rub=selling_price_rub,
            image_paths=image_paths,
            is_branded=is_branded,
            origin_verified=origin_verified,
        )
        ok, errors = await ListingValidator.validate_draft(db, product, draft)
        if not ok:
            return {"published": False, "errors": errors, "draft_id": str(draft.id)}

        publisher = AvitoPublisher()
        listing = await publisher.publish(db, product, draft, dry_run=dry_run)
        return {
            "published": listing.status in {"PUBLISHED", "DRY_RUN_PUBLISHED"},
            "listing_id": str(listing.id),
            "listing_status": listing.status,
            "source_url": listing.source_url,
        }
