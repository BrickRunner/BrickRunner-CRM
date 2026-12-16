"""Intelligence Engine: VisionMatcher, SupplierChecker, DecisionEngine, ComplianceEngine (Phase 4)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from brph.config.settings import BRPHSettings, ProductCategory
from brph.core.state_machine import ProductStatus, transition_status
from brph.db.models import (
    ChinaProduct,
    ComplianceCheck,
    MarketProduct,
    ProductCost,
    ProductDecision,
    ProductMatch,
    Supplier,
)


class ComplianceStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    REVIEW = "REVIEW"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class DecisionInputs:
    demand_score: Decimal  # 0..100 (weight 25)
    profitability_score: Decimal  # 0..100 (weight 25)
    competition_score: Decimal  # 0..100 (weight 15)
    supplier_score: Decimal  # 0..100 (weight 15)
    match_score: Decimal  # 0..100 (weight 10)
    logistics_score: Decimal  # 0..100 (weight 10)


class VisionMatcher:
    """Compares Avito product and Chinese offer on visual & attribute signals."""

    @staticmethod
    def evaluate(
        market_product: MarketProduct,
        china_product: ChinaProduct,
        *,
        visual_similarity: Decimal,
        model_match: bool,
        color_match: bool,
        construction_match: bool,
    ) -> dict[str, Any]:
        attribute_score = Decimal("0.0000")
        if model_match:
            attribute_score += Decimal("0.5000")
        if color_match:
            attribute_score += Decimal("0.2500")
        if construction_match:
            attribute_score += Decimal("0.2500")

        if visual_similarity >= Decimal("0.85") and model_match and construction_match:
            decision = "MATCHED"
        elif visual_similarity >= Decimal("0.70") and (model_match or color_match):
            decision = "REVIEW"
        else:
            decision = "REJECTED"

        return {
            "visual_similarity": visual_similarity,
            "attribute_score": attribute_score,
            "model_match": model_match,
            "color_match": color_match,
            "construction_match": construction_match,
            "decision": decision,
            "note": "Visual similarity alone never proves authenticity",
            "market_title": market_product.title,
            "china_title": china_product.title,
        }

    async def persist_match(
        self,
        db: AsyncSession,
        market_product: MarketProduct,
        china_product: ChinaProduct,
        *,
        visual_similarity: Decimal,
        model_match: bool,
        color_match: bool,
        construction_match: bool,
    ) -> ProductMatch:
        report = self.evaluate(
            market_product,
            china_product,
            visual_similarity=visual_similarity,
            model_match=model_match,
            color_match=color_match,
            construction_match=construction_match,
        )
        evidence = {
            **report,
            "visual_similarity": str(report["visual_similarity"]),
            "attribute_score": str(report["attribute_score"]),
        }
        match = ProductMatch(
            market_product_id=market_product.id,
            china_product_id=china_product.id,
            visual_score=report["visual_similarity"],
            attribute_score=report["attribute_score"],
            model_match=model_match,
            decision=report["decision"],
            evidence=evidence,
        )
        db.add(match)
        if ProductStatus(market_product.status) == ProductStatus.SUPPLIER_FOUND:
            s = transition_status(ProductStatus.SUPPLIER_FOUND, ProductStatus.MATCHING)
            target = (
                ProductStatus.MATCHED
                if report["decision"] == "MATCHED"
                else ProductStatus.REVIEW_REQUIRED
                if report["decision"] == "REVIEW"
                else ProductStatus.REJECTED
            )
            market_product.status = transition_status(s, target).value
        await db.commit()
        await db.refresh(match)
        return match


class SupplierChecker:
    """Evaluates supplier trustworthiness and origin documentation."""

    @staticmethod
    def verify_supplier(
        supplier: Supplier,
        *,
        category: ProductCategory,
        is_branded: bool,
        has_origin_proof: bool,
        min_rating: Decimal = Decimal("4.5"),
    ) -> str:
        # Branded shoes without origin proof are automatically blocked (Section 5.5)
        if category == ProductCategory.SHOES and is_branded and not has_origin_proof:
            supplier.verification_status = "BLOCKED"
            supplier.evidence = {
                **supplier.evidence,
                "block_reason": "Branded shoes require verifiable origin proof",
            }
            return "BLOCKED"

        if is_branded and not has_origin_proof:
            supplier.verification_status = "REVIEW_REQUIRED"
            return "REVIEW_REQUIRED"

        rating_ok = supplier.rating is not None and supplier.rating >= min_rating
        reviews_ok = (supplier.review_count or 0) >= 10
        if rating_ok and reviews_ok:
            supplier.verification_status = "VERIFIED"
            return "VERIFIED"

        supplier.verification_status = "REVIEW_REQUIRED"
        return "REVIEW_REQUIRED"


class DecisionEngine:
    """Weighted commercial scoring (Section 5.7)."""

    WEIGHTS = {
        "demand": Decimal("0.25"),
        "profitability": Decimal("0.25"),
        "competition": Decimal("0.15"),
        "supplier": Decimal("0.15"),
        "match": Decimal("0.10"),
        "logistics": Decimal("0.10"),
    }

    @classmethod
    def score(cls, inputs: DecisionInputs) -> tuple[Decimal, str]:
        total = (
            inputs.demand_score * cls.WEIGHTS["demand"]
            + inputs.profitability_score * cls.WEIGHTS["profitability"]
            + inputs.competition_score * cls.WEIGHTS["competition"]
            + inputs.supplier_score * cls.WEIGHTS["supplier"]
            + inputs.match_score * cls.WEIGHTS["match"]
            + inputs.logistics_score * cls.WEIGHTS["logistics"]
        ).quantize(Decimal("0.01"))

        if total >= Decimal("80.00"):
            return total, "APPROVED"
        if total >= Decimal("65.00"):
            return total, "REVIEW_REQUIRED"
        return total, "REJECTED"

    async def evaluate_product(
        self,
        db: AsyncSession,
        product: MarketProduct,
        inputs: DecisionInputs,
        *,
        model_version: str = "brph-rules-v1",
    ) -> ProductDecision:
        score_val, decision = self.score(inputs)
        record = ProductDecision(
            market_product_id=product.id,
            commercial_score=score_val,
            decision=decision,
            reasoning={
                "demand": str(inputs.demand_score),
                "profitability": str(inputs.profitability_score),
                "competition": str(inputs.competition_score),
                "supplier": str(inputs.supplier_score),
                "match": str(inputs.match_score),
                "logistics": str(inputs.logistics_score),
            },
            model_version=model_version,
        )
        db.add(record)

        cur = ProductStatus(product.status)
        if cur == ProductStatus.COST_CALCULATION:
            cur = transition_status(cur, ProductStatus.EVALUATION)
        if cur == ProductStatus.EVALUATION:
            target = (
                ProductStatus.APPROVED
                if decision == "APPROVED"
                else ProductStatus.REVIEW_REQUIRED
                if decision == "REVIEW_REQUIRED"
                else ProductStatus.REJECTED
            )
            product.status = transition_status(cur, target).value

        await db.commit()
        await db.refresh(record)
        return record


class ComplianceEngine:
    """Mandatory compliance gate before Creative Studio & Publishing (Section 5.8)."""

    @staticmethod
    def evaluate_checks(
        *,
        category: ProductCategory,
        is_branded: bool,
        has_origin_proof: bool,
        has_image_rights: bool,
        attributes_verified: bool,
        fulfillment_possible: bool,
        settings: BRPHSettings | None = None,
    ) -> tuple[ComplianceStatus, dict[str, ComplianceStatus]]:
        cfg = settings or BRPHSettings()
        rule = cfg.category_rules[category]

        if is_branded and rule.require_brand_proof:
            brand_status = (
                ComplianceStatus.PASS if has_origin_proof else ComplianceStatus.FAIL
            )
        elif is_branded:
            brand_status = (
                ComplianceStatus.PASS if has_origin_proof else ComplianceStatus.REVIEW
            )
        else:
            brand_status = ComplianceStatus.PASS

        checks = {
            "brand_authenticity": brand_status,
            "image_rights": (
                ComplianceStatus.PASS if has_image_rights else ComplianceStatus.FAIL
            ),
            "attributes_verified": (
                ComplianceStatus.PASS
                if attributes_verified
                else ComplianceStatus.UNKNOWN
            ),
            "fulfillment": (
                ComplianceStatus.PASS
                if fulfillment_possible
                else ComplianceStatus.FAIL
            ),
        }

        if all(status == ComplianceStatus.PASS for status in checks.values()):
            overall = ComplianceStatus.PASS
        elif any(status == ComplianceStatus.FAIL for status in checks.values()):
            overall = ComplianceStatus.FAIL
        elif any(status == ComplianceStatus.UNKNOWN for status in checks.values()):
            overall = ComplianceStatus.UNKNOWN
        else:
            overall = ComplianceStatus.REVIEW

        return overall, checks

    async def run_gate(
        self,
        db: AsyncSession,
        product: MarketProduct,
        *,
        is_branded: bool,
        has_origin_proof: bool,
        has_image_rights: bool,
        attributes_verified: bool,
        fulfillment_possible: bool,
    ) -> ComplianceStatus:
        cat = ProductCategory(product.category)
        overall, checks = self.evaluate_checks(
            category=cat,
            is_branded=is_branded,
            has_origin_proof=has_origin_proof,
            has_image_rights=has_image_rights,
            attributes_verified=attributes_verified,
            fulfillment_possible=fulfillment_possible,
        )
        for check_type, status in checks.items():
            db.add(
                ComplianceCheck(
                    market_product_id=product.id,
                    check_type=check_type,
                    status=status.value,
                    evidence={"is_branded": is_branded},
                )
            )

        cur = ProductStatus(product.status)
        if cur in {ProductStatus.APPROVED, ProductStatus.REVIEW_REQUIRED}:
            cur = transition_status(cur, ProductStatus.COMPLIANCE_CHECK)
        if cur == ProductStatus.COMPLIANCE_CHECK:
            if overall == ComplianceStatus.PASS:
                product.status = transition_status(
                    cur, ProductStatus.CREATIVE_PROCESSING
                ).value
            elif overall == ComplianceStatus.REVIEW:
                product.status = transition_status(
                    cur, ProductStatus.REVIEW_REQUIRED
                ).value
            else:
                # FAIL or UNKNOWN blocks publishing
                product.status = transition_status(
                    cur, ProductStatus.COMPLIANCE_FAILED
                ).value

        await db.commit()
        return overall

    @staticmethod
    async def is_product_compliant(db: AsyncSession, product_id: Any) -> bool:
        """Return True only when compliance checks exist and all latest checks are PASS."""
        rows = list(
            await db.scalars(
                select(ComplianceCheck).where(
                    ComplianceCheck.market_product_id == product_id
                )
            )
        )
        if not rows:
            return False
        latest_by_type: dict[str, ComplianceCheck] = {}
        for row in rows:
            prev = latest_by_type.get(row.check_type)
            if prev is None or row.checked_at >= prev.checked_at:
                latest_by_type[row.check_type] = row
        return all(
            c.status == ComplianceStatus.PASS.value for c in latest_by_type.values()
        )
