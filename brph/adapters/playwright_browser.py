"""Playwright persistent-profile browser adapter for BRPH (ordinary browser + AI)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from playwright.async_api import BrowserContext, Page, async_playwright

from brph.adapters.browser_agent import (
    BrowserAgentAdapter,
    BrowserTask,
    BrowserTaskResult,
    TaskStatus,
    detect_human_intervention,
)
from brph.config.settings import AsideCLIConfig
from brph.core.security import (
    assert_not_emergency_stopped,
    sanitize_untrusted_text,
    validate_marketplace_url,
)

_AVITO_EXTRACT_JS = """(limit) => {
  const bodyText = (document.body?.innerText || '').slice(0, 1500);
  const title = document.title || '';
  if (/проблем.*IP|доступ ограничен|captcha|подтвердите, что вы не робот|firewall/i.test(bodyText + ' ' + title)) {
    return { intervention: title || 'Avito verification required', items: [] };
  }
  const cards = Array.from(document.querySelectorAll('[data-marker="item"]')).slice(0, limit);
  const items = cards.map((el) => {
    const linkEl = el.querySelector('a[data-marker="item-title"]') || el.querySelector('a[href*="/"]');
    const titleEl = el.querySelector('[itemprop="name"], h3, [data-marker="item-title"]');
    const priceMeta = el.querySelector('meta[itemprop="price"]');
    const priceText = priceMeta?.getAttribute('content') || el.querySelector('[data-marker="item-price"]')?.textContent || '0';
    const numericPrice = priceText.replace(/[^0-9]/g, '') || '0';
    const imgEl = el.querySelector('img');
    const href = linkEl ? new URL(linkEl.getAttribute('href'), 'https://www.avito.ru').toString() : '';
    return {
      title: (titleEl?.textContent || '').trim(),
      price: numericPrice,
      source_url: href,
      images: imgEl?.src ? [imgEl.src] : [],
      location: (el.querySelector('[data-marker="item-address"]')?.textContent || '').trim()
    };
  }).filter(x => x.title && x.source_url && Number(x.price) > 0);
  return { page_title: title, items };
}"""

_CHINA_EXTRACT_JS = """({ limit, platform }) => {
  const bodyText = (document.body?.innerText || '').slice(0, 1500);
  const title = document.title || '';
  if (/login|signin|captcha|verify|punish|baxia|请登录|验证|安全验证|身份验证/i.test(bodyText + ' ' + title + ' ' + location.href)) {
    return { intervention: title || (platform + ' login/captcha required'), offers: [] };
  }
  if (/没有搜索结果|上传失败/i.test(bodyText)) {
    return { page_title: title, offers: [] };
  }
  const stopRe = /袜子|鞋带|包装袋|补差价|运费险|定金|商机组货/;
  const links = Array.from(document.querySelectorAll('a[href*="detail.1688.com/offer/"], a[href*="item.taobao.com/item.htm"], a[href*="detail.tmall.com/item.htm"]'));
  const seen = new Set();
  const offers = [];
  for (const a of links) {
    const href = a.href;
    if (!href || seen.has(href)) continue;
    seen.add(href);
    const card = a.closest('div[class*="Card"], div[class*="card"], div[class*="item"], li, div') || a;
    const text = (card.innerText || a.innerText || '').replace(/\\s+/g, ' ').trim();
    if (!text || stopRe.test(text)) continue;
    const priceMatch = text.match(/(?:¥|￥)\\s*([0-9]+(?:\\s*\\.\\s*[0-9]+)?)/);
    const price = priceMatch ? priceMatch[1].replace(/\\s+/g, '') : '0';
    const imgEl = card.querySelector('img');
    let imgSrc = imgEl ? (imgEl.getAttribute('src') || imgEl.getAttribute('data-src') || imgEl.getAttribute('data-lazy-src') || '') : '';
    if (imgSrc.startsWith('//')) imgSrc = 'https:' + imgSrc;
    if (Number(price) >= 10) {
      offers.push({
        title: text.slice(0, 180),
        price,
        currency: 'CNY',
        moq: 1,
        source_url: href,
        images: imgSrc.startsWith('http') ? [imgSrc] : [],
        supplier_name: platform + ' seller',
        supplier_url: href
      });
    }
    if (offers.length >= limit) break;
  }
  return { page_title: title, offers };
}"""


class PlaywrightBrowserAdapter(BrowserAgentAdapter):
    """BrowserAgentAdapter running a persistent Chromium/Chrome profile via Playwright."""

    def __init__(
        self,
        config: AsideCLIConfig | None = None,
        *,
        user_data_dir: str | Path = "browser_profiles/brph_chrome",
        headless: bool = False,
        emergency_stop_checker: Any = None,
    ) -> None:
        self.config = config or AsideCLIConfig(engine="playwright")
        self.user_data_dir = Path(user_data_dir)
        self.headless = headless
        self._emergency_stop_checker = emergency_stop_checker or (lambda: False)

    @staticmethod
    def build_avito_url(task: BrowserTask) -> str:
        explicit_url = task.input.get("url")
        if isinstance(explicit_url, str) and explicit_url.strip():
            return validate_marketplace_url(explicit_url)
        keywords = task.input.get("keywords") or []
        query = " ".join(str(k).strip() for k in keywords if str(k).strip())
        if not query:
            query = str(task.input.get("query") or task.input.get("theme") or "кроссовки")
        return validate_marketplace_url(f"https://www.avito.ru/all?q={quote_plus(query)}")

    async def _run_avito(self, context: BrowserContext, task: BrowserTask) -> BrowserTaskResult:
        url = self.build_avito_url(task)
        max_results = int(task.input.get("max_results", 40))
        page = await context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(2500)
            await page.evaluate("() => window.scrollBy(0, 1400)")
            await page.wait_for_timeout(1500)
            data = await page.evaluate(_AVITO_EXTRACT_JS, max_results)
            if isinstance(data, dict) and data.get("intervention"):
                return BrowserTaskResult(
                    task_id=task.task_id,
                    status=TaskStatus.NEEDS_HUMAN_INTERVENTION,
                    intervention_reason=str(data["intervention"]),
                    errors=[str(data["intervention"])],
                )
            return BrowserTaskResult(
                task_id=task.task_id,
                status=TaskStatus.COMPLETED,
                result=data if isinstance(data, dict) else {"items": []},
            )
        finally:
            await page.close()

    async def _run_taobao_image(
        self, context: BrowserContext, task: BrowserTask, image_path: str
    ) -> BrowserTaskResult:
        max_results = int(task.input.get("max_results", 30))
        page = await context.new_page()
        search_page: Page | None = None
        try:
            await page.goto("https://www.taobao.com/", wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(2500)
            if reason := detect_human_intervention(await page.title() + " " + page.url):
                return BrowserTaskResult(
                    task_id=task.task_id,
                    status=TaskStatus.NEEDS_HUMAN_INTERVENTION,
                    intervention_reason=reason,
                    errors=[f"Taobao requires manual check: {reason}"],
                )

            before_pages = set(context.pages)
            cam = page.locator(".image-search-icon-pic").first
            if await cam.count() > 0:
                try:
                    async with page.expect_file_chooser(timeout=5000) as fc_info:
                        await cam.click(force=True)
                    fc = await fc_info.value
                    await fc.set_files(image_path)
                except Exception:
                    await page.locator("input#image-search-custom-file-input").set_input_files(
                        image_path
                    )
            else:
                await page.locator("input#image-search-custom-file-input").set_input_files(
                    image_path
                )

            # Wait up to 15s for the search results tab to open
            for _ in range(30):
                await asyncio.sleep(0.5)
                for p in context.pages:
                    if p not in before_pages and "s.taobao.com/search" in p.url:
                        search_page = p
                        break
                if search_page is not None:
                    break
                if "s.taobao.com/search" in page.url:
                    search_page = page
                    break

            if search_page is None:
                for p in context.pages:
                    if p not in before_pages and any(
                        m in p.url for m in ("identity_verify", "login", "punish", "baxia")
                    ):
                        return BrowserTaskResult(
                            task_id=task.task_id,
                            status=TaskStatus.NEEDS_HUMAN_INTERVENTION,
                            intervention_reason="Taobao verification required",
                            errors=["Taobao opened verification/login page in browser"],
                        )
                return BrowserTaskResult(
                    task_id=task.task_id,
                    status=TaskStatus.COMPLETED,
                    result={"page_title": "Taobao search tab not opened", "offers": []},
                )

            await search_page.wait_for_load_state("domcontentloaded", timeout=30000)
            await search_page.wait_for_timeout(3500)
            await search_page.evaluate("() => window.scrollBy(0, 900)")
            await search_page.wait_for_timeout(1500)
            data = await search_page.evaluate(
                _CHINA_EXTRACT_JS, {"limit": max_results, "platform": "taobao"}
            )
            if isinstance(data, dict) and data.get("intervention"):
                return BrowserTaskResult(
                    task_id=task.task_id,
                    status=TaskStatus.NEEDS_HUMAN_INTERVENTION,
                    intervention_reason=str(data["intervention"]),
                    errors=[str(data["intervention"])],
                )
            return BrowserTaskResult(
                task_id=task.task_id,
                status=TaskStatus.COMPLETED,
                result=data if isinstance(data, dict) else {"offers": []},
            )
        finally:
            if search_page and search_page is not page and not search_page.is_closed():
                await search_page.close()
            if not page.is_closed():
                await page.close()

    async def _run_1688_image(
        self, context: BrowserContext, task: BrowserTask, image_path: str
    ) -> BrowserTaskResult:
        max_results = int(task.input.get("max_results", 30))
        page = await context.new_page()
        try:
            await page.goto(
                "https://air.1688.com/kapp/1688-global/sales/search?tab=imageSearch&charset=utf8",
                wait_until="domcontentloaded",
                timeout=45000,
            )
            inp = page.locator("input.beacon-upload-input")
            await inp.wait_for(state="attached", timeout=10000)
            await inp.set_input_files(image_path)
            await page.wait_for_timeout(7000)
            data = await page.evaluate(
                _CHINA_EXTRACT_JS, {"limit": max_results, "platform": "1688"}
            )
            if isinstance(data, dict) and data.get("intervention"):
                return BrowserTaskResult(
                    task_id=task.task_id,
                    status=TaskStatus.NEEDS_HUMAN_INTERVENTION,
                    intervention_reason=str(data["intervention"]),
                    errors=[str(data["intervention"])],
                )
            return BrowserTaskResult(
                task_id=task.task_id,
                status=TaskStatus.COMPLETED,
                result=data if isinstance(data, dict) else {"offers": []},
            )
        finally:
            if not page.is_closed():
                await page.close()

    async def run_task(self, task: BrowserTask) -> BrowserTaskResult:
        assert_not_emergency_stopped(bool(self._emergency_stop_checker()))
        self.user_data_dir.mkdir(parents=True, exist_ok=True)
        try:
            async with async_playwright() as p:
                context = await p.chromium.launch_persistent_context(
                    user_data_dir=str(self.user_data_dir),
                    channel="chrome",
                    headless=self.headless,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                try:
                    if task.target == "avito":
                        return await self._run_avito(context, task)
                    image_path = str(task.input.get("image_path") or "").strip()
                    if not image_path:
                        return BrowserTaskResult(
                            task_id=task.task_id,
                            status=TaskStatus.COMPLETED,
                            result={"offers": []},
                        )
                    if task.target == "taobao":
                        return await self._run_taobao_image(context, task, image_path)
                    if task.target == "1688":
                        return await self._run_1688_image(context, task, image_path)
                    return BrowserTaskResult(
                        task_id=task.task_id,
                        status=TaskStatus.FAILED,
                        errors=[f"Unsupported target: {task.target}"],
                    )
                finally:
                    await context.close()
        except Exception as exc:
            return BrowserTaskResult(
                task_id=task.task_id,
                status=TaskStatus.FAILED,
                errors=[sanitize_untrusted_text(str(exc), max_length=600)],
            )

    async def resume_task(
        self, task_id: str, session_id: str, prompt: str = "Continue task"
    ) -> BrowserTaskResult:
        return BrowserTaskResult(
            task_id=task_id,
            status=TaskStatus.FAILED,
            errors=["Re-run the job after completing verification in the browser profile."],
        )

    async def stop_session(self, session_id: str) -> bool:
        return True
