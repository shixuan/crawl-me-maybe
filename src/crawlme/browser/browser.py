"""Own a local Chromium instance or attach to an external browser."""

from __future__ import annotations

import logging
from contextlib import AsyncExitStack
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.async_api import Browser as PlaywrightBrowser
    from playwright.async_api import BrowserContext

logger = logging.getLogger(__name__)


class Browser:
    def __init__(self, browser: PlaywrightBrowser, context: BrowserContext, resources: AsyncExitStack) -> None:
        self._browser = browser
        self.context = context
        self._resources = resources

    @classmethod
    async def launch(
        cls,
        *,
        headless: bool,
        storage_state: dict[str, Any] | None = None,
        user_agent: str | None = None,
        timeout_ms: int | None = None,
    ) -> Browser:
        from playwright.async_api import async_playwright

        async with AsyncExitStack() as resources:
            pw = await resources.enter_async_context(async_playwright())
            browser = await pw.chromium.launch(headless=headless)
            resources.push_async_callback(browser.close)
            options: dict[str, Any] = {}
            if user_agent:
                options["user_agent"] = user_agent
            if storage_state:
                options["storage_state"] = storage_state
            context = await browser.new_context(**options)
            resources.push_async_callback(context.close)
            if timeout_ms is not None:
                context.set_default_timeout(timeout_ms)
            return cls(browser, context, resources.pop_all())

    @classmethod
    async def connect(cls, cdp_url: str) -> Browser:
        from playwright.async_api import async_playwright

        async with AsyncExitStack() as resources:
            pw = await resources.enter_async_context(async_playwright())
            browser = await pw.chromium.connect_over_cdp(cdp_url, timeout=30_000)
            if not browser.contexts:
                raise RuntimeError("the connected browser has no context")
            # The external browser and its tabs belong to the user.
            return cls(browser, browser.contexts[0], resources.pop_all())

    def is_connected(self) -> bool:
        return bool(self._browser.is_connected())

    async def close(self) -> None:
        try:
            await self._resources.aclose()
        except Exception:
            logger.warning("browser.close_failed", exc_info=True)
