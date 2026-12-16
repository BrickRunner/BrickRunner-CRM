"""End-to-end pipeline test against PostgreSQL (Phases 2-7 + Dashboard API)."""

from decimal import Decimal
import os
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete

os.environ["BRPH_DB_NULLPOOL"] = "1"

from brph.adapters.browser_agent import (  # noqa: E402
    BrowserAgentAdapter,
    BrowserTask,
    BrowserTaskResult,
    TaskStatus,
)
from brph.agents.china_finder import ChinaFinder  # noqa: E402
from brph.agents.market_scanner import MarketScanner  # noqa: E402
from brph.api.app import app  # noqa: E402
from brph.config.settings import ProductCategory  # noqa: E402
from brph.core.state_machine import ProductStatus  # noqa: E402
from brph.db.models import MarketProduct, Supplier  # noqa: E402
from brph.db.session import AsyncSessionLocal, engine  # noqa: E402
from brph.services.analytics import AnalyticsEngine  # noqa: E402
from brph.services.pipeline import ProductOrchestrator  # noqa: E402
from brph.services.shop_integration import ShopIntegrationService  # noqa: E402


class _MockPipelineAdapter(BrowserAgentAdapter):
    def __init__(self, run_tag: str) -> None:
        self.run_tag = run_tag

    async def run_task(self, task: BrowserTask) -> BrowserTaskResult:
        if task.target == "avito":
            return BrowserTaskResult(
                task_id=task.task_id,
                status=TaskStatus.COMPLETED,
                result={
                    "items": [
                        {
                            "title": f"Trail Running Vest {self.run_tag}",
                            "brand": f"BrickTrail{self.run_tag}",
                            "model": f"Vest-Pro-{self.run_tag}",
                            "price": "5900",
                            "source_url": f"https://www.avito.ru/moskva/item-{self.run_tag}",
                            "location": "Москва",
                            "market_opportunity": "85",
                            "images": ["https://www.avito.st/img/vest1.jpg"],
                        }
                    ]
                },
            )
        return BrowserTaskResult(
            task_id=task.task_id,
            status=TaskStatus.COMPLETED,
            result={
                "offers": [
                    {
                        "title": f"Trail Vest Offer {task.target} {self.run_tag}",
                        "price": "120",
                        "currency": "CNY",
                        "moq": 2,
                        "source_url": f"https://detail.{task.target}.com/offer/{self.run_tag}.html",
                        "supplier_name": f"Factory {self.run_tag}",
                        "supplier_url": f"https://shop.{task.target}.com/{self.run_tag}",
                        "supplier_rating": "4.8",
                        "supplier_review_count": 55,
                        "variants": {"sizes": ["M", "L"]},
                        "images": ["https://cbu01.alicdn.com/img/vest.jpg"],
                    }
                ]
            },
        )

    async def resume_task(
        self, task_id: str, session_id: str, prompt: str = "Continue"
    ) -> BrowserTaskResult:
        return BrowserTaskResult(task_id=task_id, status=TaskStatus.COMPLETED)

    async def stop_session(self, session_id: str) -> bool:
        return True


@pytest.mark.asyncio
async def test_full_e2e_pipeline_and_api_surfaces() -> None:
    tag = uuid4().hex[:8]
    adapter = _MockPipelineAdapter(tag)

    async with AsyncSessionLocal() as db:
        # Phase 2: Market Scanner
        status, products, _ = await MarketScanner(adapter).scan(
            db,
            category=ProductCategory.ACCESSORIES,
            keywords=["trail vest"],
            theme="trail running",
        )
        assert status == TaskStatus.COMPLETED
        assert len(products) == 1
        product = products[0]
        assert product.status == ProductStatus.DUPLICATE_CHECKED.value

        # Phase 3: China Finder (1688 + Taobao)
        c_status, offers, _ = await ChinaFinder(adapter).find_for_product(
            db, product, platforms=("1688", "taobao")
        )
        assert c_status == TaskStatus.COMPLETED
        assert len(offers) == 2
        assert product.status == ProductStatus.SUPPLIER_FOUND.value

        supplier = await db.get(Supplier, offers[0].supplier_id)

        # Phase 4: Intelligence Engine
        eval_res = await ProductOrchestrator.evaluate_candidate(
            db,
            product,
            offers[0],
            exchange_rate_cny_rub=Decimal("13.50"),
            target_selling_price_rub=Decimal("5900.00"),
            is_branded=False,
            has_origin_proof=True,
            has_image_rights=True,
            attributes_verified=True,
            fulfillment_possible=True,
            supplier=supplier,
        )
        assert eval_res["decision"] == "APPROVED"
        assert eval_res["compliance_status"] == "PASS"
        assert eval_res["product_status"] == ProductStatus.CREATIVE_PROCESSING.value

        # Phase 5 & 6: Creative Studio + Validator + Dry Run Publisher (and idempotency)
        pub1 = await ProductOrchestrator.prepare_and_publish(
            db,
            product,
            selling_price_rub=Decimal("5900.00"),
            image_paths=["/tmp/vest_clean.png"],
            dry_run=True,
        )
        assert pub1["published"] is True
        assert pub1["listing_status"] == "DRY_RUN_PUBLISHED"
        assert product.status == ProductStatus.PUBLISHED.value

        # Phase 7 & Shop Integration
        shop_payload = await ShopIntegrationService.build_sync_payload(db, product)
        assert shop_payload.stock_status == "on_order"
        assert shop_payload.listing_status == "DRY_RUN_PUBLISHED"

        analytics = await AnalyticsEngine.summarize(db)
        assert analytics["total_products"] >= 1

        # Verify extended Dashboard API endpoints
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            assert (await client.get("/api/products")).status_code == 200
            assert (await client.get("/api/sourcing")).status_code == 200
            assert (await client.get("/api/publishing")).status_code == 200
            assert (await client.get("/api/analytics")).status_code == 200
            sim = await client.post(
                "/api/economics/simulate",
                json={
                    "price_cny": 120,
                    "exchange_rate": 13.5,
                    "target_selling_price_rub": 5900,
                },
            )
            assert sim.status_code == 200
            assert len(sim.json()["scenarios"]) == 5

        # Cleanup test records
        await db.execute(delete(MarketProduct).where(MarketProduct.id == product.id))
        await db.execute(
            delete(Supplier).where(Supplier.source_url.like(f"%{tag}%"))
        )
        await db.commit()

    await engine.dispose()
