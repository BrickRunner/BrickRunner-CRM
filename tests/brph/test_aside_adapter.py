"""Unit tests for AsideCLIAdapter command building, timeouts, and CAPTCHA handling."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from brph.adapters.browser_agent import (
    AsideCLIAdapter,
    BrowserTask,
    TaskStatus,
)
from brph.config.settings import AsideCLIConfig
from brph.core.security import EmergencyStopError, SecurityViolationError


def test_build_exec_command_uses_guard_and_profile() -> None:
    adapter = AsideCLIAdapter(
        AsideCLIConfig(binary="aside", profile="brph_dev", effort="high")
    )
    task = BrowserTask(
        agent="market_scanner",
        target="avito",
        action="search_products",
        input={"url": "https://www.avito.ru/moskva", "category": "clothing"},
    )
    argv = adapter.build_exec_command(task)
    assert argv[:2] == ["aside", "exec"]
    assert "--permission" in argv
    assert argv[argv.index("--permission") + 1] == "guard"
    assert argv[argv.index("--profile") + 1] == "brph_dev"
    assert argv[argv.index("--effort") + 1] == "high"
    assert "TASK_JSON:" in argv[-1]


def test_build_exec_command_blocks_disallowed_url() -> None:
    adapter = AsideCLIAdapter()
    task = BrowserTask(
        agent="market_scanner",
        target="avito",
        action="open",
        input={"url": "http://169.254.169.254/latest/meta-data/"},
    )
    with pytest.raises(SecurityViolationError):
        adapter.build_exec_command(task)


@pytest.mark.asyncio
async def test_captcha_triggers_needs_human_intervention() -> None:
    adapter = AsideCLIAdapter()
    task = BrowserTask(
        agent="market_scanner",
        target="avito",
        action="search_products",
        input={"category": "shoes"},
    )
    with patch.object(
        adapter,
        "_run_subprocess",
        new=AsyncMock(
            return_value=(1, "Session ses_01ABC99 paused: CAPTCHA detected", "")
        ),
    ):
        res = await adapter.run_task(task)
    assert res.status == TaskStatus.NEEDS_HUMAN_INTERVENTION
    assert res.session_id == "ses_01ABC99"
    assert res.intervention_reason is not None


@pytest.mark.asyncio
async def test_resume_and_emergency_stop() -> None:
    stopped = True
    adapter = AsideCLIAdapter(emergency_stop_checker=lambda: stopped)
    task = BrowserTask(agent="market_scanner", target="avito", action="search")
    with pytest.raises(EmergencyStopError):
        await adapter.run_task(task)

    stopped = False
    with patch.object(
        adapter,
        "_run_subprocess",
        new=AsyncMock(return_value=(0, '{"products_found": 12}', "")),
    ):
        res = await adapter.resume_task(task.task_id, "ses_01ABC99", "Continue")
    assert res.status == TaskStatus.COMPLETED
    assert res.result == {"products_found": 12}


@pytest.mark.asyncio
async def test_timeout_returns_failed_status() -> None:
    adapter = AsideCLIAdapter(AsideCLIConfig(timeout_seconds=30))
    task = BrowserTask(agent="china_finder", target="1688", action="search")
    with patch.object(
        adapter,
        "_run_subprocess",
        new=AsyncMock(side_effect=asyncio.TimeoutError),
    ):
        res = await adapter.run_task(task)
    assert res.status == TaskStatus.FAILED
    assert "timed out" in res.errors[0]


@pytest.mark.asyncio
async def test_avito_ip_block_string_triggers_intervention_even_on_rc_zero() -> None:
    adapter = AsideCLIAdapter()
    task = BrowserTask(agent="market_scanner", target="avito", action="search_products")
    with patch.object(
        adapter,
        "_run_subprocess",
        new=AsyncMock(
            return_value=(
                0,
                "**NEEDS_HUMAN_INTERVENTION**\nАвито показал сообщение, что страница не загрузилась из-за проблем с IP и требуется проверка.",
                "",
            )
        ),
    ):
        res = await adapter.run_task(task)
    assert res.status == TaskStatus.NEEDS_HUMAN_INTERVENTION


@pytest.mark.asyncio
async def test_aside_repl_adapter_extracts_items_and_detects_intervention() -> None:
    from brph.adapters.browser_agent import AsideREPLAdapter

    adapter = AsideREPLAdapter(AsideCLIConfig(engine="aside_repl", profile="prof1"))
    task = BrowserTask(
        agent="market_scanner",
        target="avito",
        action="search_products",
        input={"keywords": ["майка Nike Aeroswift"]},
    )
    with patch.object(
        adapter,
        "_run_subprocess",
        new=AsyncMock(
            return_value=(
                0,
                '{"page_title":"Avito","items":[{"title":"Майка Nike Aeroswift","price":"3500","source_url":"https://www.avito.ru/moskva/123","images":[]}]}',
                "",
            )
        ),
    ):
        res = await adapter.run_task(task)
    assert res.status == TaskStatus.COMPLETED
    assert len(res.result["items"]) == 1

    with patch.object(
        adapter,
        "_run_subprocess",
        new=AsyncMock(
            return_value=(
                0,
                '{"intervention":"Доступ ограничен","items":[]}',
                "",
            )
        ),
    ):
        res_blocked = await adapter.run_task(task)
    assert res_blocked.status == TaskStatus.NEEDS_HUMAN_INTERVENTION


def test_hybrid_adapter_routes_avito_to_repl_and_china_to_cli() -> None:
    from brph.adapters.browser_agent import (
        AsideCLIAdapter,
        AsideREPLAdapter,
        HybridAsideAdapter,
        build_browser_adapter,
    )

    hybrid = build_browser_adapter(AsideCLIConfig(engine="hybrid"))
    assert isinstance(hybrid, HybridAsideAdapter)
    assert isinstance(hybrid._select("avito"), AsideREPLAdapter)
    assert isinstance(hybrid._select("taobao"), AsideCLIAdapter)
    assert isinstance(hybrid._select("1688"), AsideCLIAdapter)


def test_playwright_adapter_factory_and_url_builder() -> None:
    from brph.adapters.browser_agent import build_browser_adapter
    from brph.adapters.playwright_browser import PlaywrightBrowserAdapter

    adapter = build_browser_adapter(AsideCLIConfig(engine="playwright"))
    assert isinstance(adapter, PlaywrightBrowserAdapter)
    url = adapter.build_avito_url(
        BrowserTask(
            agent="market_scanner",
            target="avito",
            action="search_products",
            input={"keywords": ["майка Nike Aeroswift"]},
        )
    )
    assert url.startswith("https://www.avito.ru/all?q=")
