"""BRPH configuration, user-selectable categories, and runtime guardrails."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")


class ProductCategory(str, Enum):
    """User-selectable product categories for discovery and compliance."""

    SHOES = "shoes"
    CLOTHING = "clothing"
    ACCESSORIES = "accessories"
    THEME = "theme"


@dataclass(frozen=True)
class CategoryRule:
    """Category-specific economics and compliance thresholds."""

    category: ProductCategory
    min_margin_percent: Decimal
    require_brand_proof: bool = True
    theme_label: str = ""
    keywords: tuple[str, ...] = ()


def default_category_rules() -> dict[ProductCategory, CategoryRule]:
    """Return conservative starter rules for each supported category."""
    return {
        ProductCategory.SHOES: CategoryRule(
            category=ProductCategory.SHOES,
            min_margin_percent=Decimal("25.00"),
            require_brand_proof=True,
        ),
        ProductCategory.CLOTHING: CategoryRule(
            category=ProductCategory.CLOTHING,
            min_margin_percent=Decimal("30.00"),
            require_brand_proof=True,
        ),
        ProductCategory.ACCESSORIES: CategoryRule(
            category=ProductCategory.ACCESSORIES,
            min_margin_percent=Decimal("35.00"),
            require_brand_proof=False,
        ),
        ProductCategory.THEME: CategoryRule(
            category=ProductCategory.THEME,
            min_margin_percent=Decimal("30.00"),
            require_brand_proof=False,
        ),
    }


@dataclass(frozen=True)
class AsideCLIConfig:
    """Settings for the Aside CLI browser agent adapter."""

    binary: str = "aside"
    engine: str = "aside_repl"
    profile: str | None = None
    host: str | None = None
    permission_mode: str = "guard"
    speed: str = "fast"
    effort: str = "low"
    model: str | None = None
    timeout_seconds: int = 120


@dataclass
class BRPHSettings:
    """Top-level BRPH runtime settings."""

    environment: str = "development"
    max_parallel_sessions: int = 1
    publishing_enabled: bool = False
    dry_run: bool = True
    max_daily_listings: int = 3
    emergency_stop: bool = False
    active_categories: tuple[ProductCategory, ...] = (
        ProductCategory.SHOES,
        ProductCategory.CLOTHING,
        ProductCategory.ACCESSORIES,
        ProductCategory.THEME,
    )
    category_rules: dict[ProductCategory, CategoryRule] = field(
        default_factory=default_category_rules
    )
    aside_cli: AsideCLIConfig = field(default_factory=AsideCLIConfig)

    @classmethod
    def from_env(cls) -> "BRPHSettings":
        """Build settings from environment variables with safe defaults."""
        aside_cfg = AsideCLIConfig(
            binary=os.getenv("BRPH_ASIDE_BINARY", "aside").strip() or "aside",
            engine=os.getenv("BRPH_BROWSER_ENGINE", "aside_repl").strip() or "aside_repl",
            profile=os.getenv("BRPH_ASIDE_PROFILE", "").strip() or None,
            host=os.getenv("BRPH_ASIDE_HOST", "").strip() or None,
            permission_mode="guard",  # Always enforce guard mode by default
            speed=os.getenv("BRPH_ASIDE_SPEED", "fast").strip() or "fast",
            effort=os.getenv("BRPH_ASIDE_EFFORT", "low").strip() or "low",
            model=os.getenv("BRPH_ASIDE_MODEL", "").strip() or None,
            timeout_seconds=max(30, int(os.getenv("BRPH_BROWSER_TIMEOUT", "120"))),
        )
        return cls(
            environment=os.getenv("BRPH_ENV", "development").strip() or "development",
            max_parallel_sessions=1,
            publishing_enabled=os.getenv("BRPH_PUBLISHING_ENABLED", "false").lower()
            in {"1", "true", "yes"},
            dry_run=os.getenv("BRPH_DRY_RUN", "true").lower()
            not in {"0", "false", "no"},
            emergency_stop=os.getenv("BRPH_EMERGENCY_STOP", "false").lower()
            in {"1", "true", "yes"},
            aside_cli=aside_cfg,
        )
