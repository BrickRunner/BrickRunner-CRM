"""Unit tests for ProfitEngine (Decimal), DecisionEngine, SupplierChecker, ComplianceEngine."""

from decimal import Decimal

from brph.agents.intelligence import (
    ComplianceEngine,
    ComplianceStatus,
    DecisionEngine,
    DecisionInputs,
    SupplierChecker,
)
from brph.config.settings import ProductCategory
from brph.db.models import Supplier
from brph.services.profit_engine import CostInputs, ProfitEngine


def test_profit_engine_decimal_calculations() -> None:
    inputs = CostInputs(
        price_cny=Decimal("200.00"),
        exchange_rate=Decimal("13.50"),
        target_selling_price_rub=Decimal("8000.00"),
        china_logistics_rub=Decimal("300.00"),
        international_logistics_rub=Decimal("1200.00"),
        marketplace_fee_percent=Decimal("5.00"),
        tax_percent=Decimal("6.00"),
        return_reserve_percent=Decimal("2.00"),
    )
    res = ProfitEngine.calculate(inputs, min_margin_percent=Decimal("25.00"))
    assert res.purchase_cost_rub == Decimal("2700.00")
    assert res.total_cost_rub == Decimal("4200.00")
    assert res.marketplace_fees_rub == Decimal("400.00")
    assert res.taxes_rub == Decimal("480.00")
    assert res.return_reserve_rub == Decimal("160.00")
    assert res.net_profit_rub == Decimal("2760.00")
    assert res.margin_percent == Decimal("34.50")
    assert res.min_selling_price_rub == Decimal("6774.19")

    scenarios = ProfitEngine.scenario_analysis(inputs)
    assert len(scenarios) == 5
    assert scenarios[2]["rate_shift_percent"] == "0.00"


def test_supplier_checker_blocks_unverified_branded_shoes() -> None:
    sup = Supplier(
        platform="1688",
        name="Test Factory",
        source_url="https://shop.1688.com/factory1",
        rating=Decimal("4.9"),
        review_count=120,
        verification_status="UNKNOWN",
        evidence={},
    )
    status = SupplierChecker.verify_supplier(
        sup,
        category=ProductCategory.SHOES,
        is_branded=True,
        has_origin_proof=False,
    )
    assert status == "BLOCKED"
    assert sup.verification_status == "BLOCKED"


def test_decision_engine_thresholds() -> None:
    _, d_high = DecisionEngine.score(
        DecisionInputs(
            demand_score=Decimal("90"),
            profitability_score=Decimal("85"),
            competition_score=Decimal("80"),
            supplier_score=Decimal("85"),
            match_score=Decimal("90"),
            logistics_score=Decimal("80"),
        )
    )
    assert d_high == "APPROVED"

    _, d_mid = DecisionEngine.score(
        DecisionInputs(
            demand_score=Decimal("70"),
            profitability_score=Decimal("70"),
            competition_score=Decimal("70"),
            supplier_score=Decimal("70"),
            match_score=Decimal("70"),
            logistics_score=Decimal("70"),
        )
    )
    assert d_mid == "REVIEW_REQUIRED"

    _, d_low = DecisionEngine.score(
        DecisionInputs(
            demand_score=Decimal("40"),
            profitability_score=Decimal("50"),
            competition_score=Decimal("40"),
            supplier_score=Decimal("50"),
            match_score=Decimal("40"),
            logistics_score=Decimal("50"),
        )
    )
    assert d_low == "REJECTED"


def test_compliance_engine_blocks_unknown_and_fail() -> None:
    overall_fail, _ = ComplianceEngine.evaluate_checks(
        category=ProductCategory.SHOES,
        is_branded=True,
        has_origin_proof=False,
        has_image_rights=True,
        attributes_verified=True,
        fulfillment_possible=True,
    )
    assert overall_fail == ComplianceStatus.FAIL

    overall_unknown, _ = ComplianceEngine.evaluate_checks(
        category=ProductCategory.ACCESSORIES,
        is_branded=False,
        has_origin_proof=False,
        has_image_rights=True,
        attributes_verified=False,
        fulfillment_possible=True,
    )
    assert overall_unknown == ComplianceStatus.UNKNOWN

    overall_pass, _ = ComplianceEngine.evaluate_checks(
        category=ProductCategory.CLOTHING,
        is_branded=False,
        has_origin_proof=False,
        has_image_rights=True,
        attributes_verified=True,
        fulfillment_possible=True,
    )
    assert overall_pass == ComplianceStatus.PASS


def test_brickrunner_china_cost_formula() -> None:
    res = ProfitEngine.calculate_brickrunner_china_formula(
        price_cny=Decimal("100.00"),
        target_selling_price_rub=Decimal("3000.00"),
    )
    # 13 * 100 + 4 * 100 + 20 = 1720.00
    assert res.purchase_cost_rub == Decimal("1300.00")
    assert res.total_cost_rub == Decimal("1720.00")
