"""Exact Decimal Profit Engine for BRPH (Section 5.6)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

QUANT_2 = Decimal("0.01")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(QUANT_2, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CostInputs:
    """Inputs for unit-economics calculation (all monetary values in Decimal)."""

    price_cny: Decimal
    exchange_rate: Decimal
    target_selling_price_rub: Decimal
    china_logistics_rub: Decimal = Decimal("0")
    international_logistics_rub: Decimal = Decimal("0")
    customs_rub: Decimal = Decimal("0")
    other_expenses_rub: Decimal = Decimal("0")
    marketplace_fee_percent: Decimal = Decimal("5.00")
    tax_percent: Decimal = Decimal("6.00")
    return_reserve_percent: Decimal = Decimal("2.00")


@dataclass(frozen=True)
class CostBreakdown:
    """Calculated economics breakdown."""

    purchase_cost_rub: Decimal
    total_cost_rub: Decimal
    marketplace_fees_rub: Decimal
    taxes_rub: Decimal
    return_reserve_rub: Decimal
    net_profit_rub: Decimal
    margin_percent: Decimal
    min_selling_price_rub: Decimal


class ProfitEngine:
    """Deterministic financial calculator using Python Decimal."""

    @staticmethod
    def calculate(inputs: CostInputs, min_margin_percent: Decimal = Decimal("25.00")) -> CostBreakdown:
        if inputs.price_cny < 0 or inputs.exchange_rate <= 0:
            raise ValueError("price_cny must be >= 0 and exchange_rate must be > 0")
        if inputs.target_selling_price_rub <= 0:
            raise ValueError("target_selling_price_rub must be > 0")

        purchase_cost = _q2(inputs.price_cny * inputs.exchange_rate)
        total_cost = _q2(
            purchase_cost
            + inputs.china_logistics_rub
            + inputs.international_logistics_rub
            + inputs.customs_rub
            + inputs.other_expenses_rub
        )

        hundred = Decimal("100")
        selling = inputs.target_selling_price_rub
        marketplace_fees = _q2(selling * inputs.marketplace_fee_percent / hundred)
        taxes = _q2(selling * inputs.tax_percent / hundred)
        return_reserve = _q2(selling * inputs.return_reserve_percent / hundred)

        net_profit = _q2(selling - total_cost - marketplace_fees - taxes - return_reserve)
        margin = _q2((net_profit / selling) * hundred)

        # Solve P - total_cost - P*(fee+tax+return)/100 = P*(min_margin/100)
        deduction_ratio = (
            inputs.marketplace_fee_percent
            + inputs.tax_percent
            + inputs.return_reserve_percent
            + min_margin_percent
        ) / hundred
        if deduction_ratio >= Decimal("1"):
            raise ValueError("Combined fees, taxes, and target margin cannot be >= 100%")
        min_selling_price = _q2(total_cost / (Decimal("1") - deduction_ratio))

        return CostBreakdown(
            purchase_cost_rub=purchase_cost,
            total_cost_rub=total_cost,
            marketplace_fees_rub=marketplace_fees,
            taxes_rub=taxes,
            return_reserve_rub=return_reserve,
            net_profit_rub=net_profit,
            margin_percent=margin,
            min_selling_price_rub=min_selling_price,
        )

    @classmethod
    def scenario_analysis(
        cls,
        inputs: CostInputs,
        min_margin_percent: Decimal = Decimal("25.00"),
        rate_shifts: tuple[Decimal, ...] = (
            Decimal("-0.10"),
            Decimal("-0.05"),
            Decimal("0.00"),
            Decimal("0.05"),
            Decimal("0.10"),
        ),
    ) -> list[dict[str, str]]:
        """Simulate net profit and margin across exchange-rate shifts."""
        scenarios: list[dict[str, str]] = []
        for shift in rate_shifts:
            shifted_rate = (inputs.exchange_rate * (Decimal("1") + shift)).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            )
            shifted_inputs = CostInputs(
                price_cny=inputs.price_cny,
                exchange_rate=shifted_rate,
                target_selling_price_rub=inputs.target_selling_price_rub,
                china_logistics_rub=inputs.china_logistics_rub,
                international_logistics_rub=inputs.international_logistics_rub,
                customs_rub=inputs.customs_rub,
                other_expenses_rub=inputs.other_expenses_rub,
                marketplace_fee_percent=inputs.marketplace_fee_percent,
                tax_percent=inputs.tax_percent,
                return_reserve_percent=inputs.return_reserve_percent,
            )
            res = cls.calculate(shifted_inputs, min_margin_percent=min_margin_percent)
            scenarios.append(
                {
                    "rate_shift_percent": str(_q2(shift * Decimal("100"))),
                    "exchange_rate": str(shifted_rate),
                    "total_cost_rub": str(res.total_cost_rub),
                    "net_profit_rub": str(res.net_profit_rub),
                    "margin_percent": str(res.margin_percent),
                }
            )
        return scenarios


    @classmethod
    def calculate_brickrunner_china_formula(
        cls,
        *,
        price_cny: Decimal,
        target_selling_price_rub: Decimal,
        marketplace_fee_percent: Decimal = Decimal("5.00"),
        tax_percent: Decimal = Decimal("6.00"),
        return_reserve_percent: Decimal = Decimal("2.00"),
        min_margin_percent: Decimal = Decimal("25.00"),
    ) -> CostBreakdown:
        """BrickRunner formula: total_cost = 13 * price_cny + 4 * price_cny + 20 RUB."""
        logistics_rub = _q2(price_cny * Decimal("4") + Decimal("20"))
        inputs = CostInputs(
            price_cny=price_cny,
            exchange_rate=Decimal("13.0000"),
            target_selling_price_rub=target_selling_price_rub,
            china_logistics_rub=Decimal("0"),
            international_logistics_rub=logistics_rub,
            marketplace_fee_percent=marketplace_fee_percent,
            tax_percent=tax_percent,
            return_reserve_percent=return_reserve_percent,
        )
        return cls.calculate(inputs, min_margin_percent=min_margin_percent)
