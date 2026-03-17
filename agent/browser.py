import os
import asyncio
from pathlib import Path
from typing import Optional
from playwright.async_api import async_playwright, Browser, Page, BrowserContext
from rich.console import Console

console = Console()

SCREENSHOTS_DIR = Path(__file__).parent.parent / "screenshots"


class BrowserManager:
    """Async context manager that wraps a Playwright Chromium browser."""

    def __init__(self, headless: Optional[bool] = None) -> None:
        env_headless = os.getenv("HEADLESS", "false").lower() == "true"
        self.headless = headless if headless is not None else env_headless
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None

    async def __aenter__(self) -> "BrowserManager":
        await self.launch()
        return self

    async def __aexit__(self, *_) -> None:
        await self.close()

    async def launch(self) -> None:
        SCREENSHOTS_DIR.mkdir(exist_ok=True)
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        self._context = await self._browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        self._page = await self._context.new_page()
        console.log(f"[green]Browser launched[/green] (headless={self.headless})")

    async def get_page(self) -> Page:
        if self._page is None:
            raise RuntimeError("Browser not launched. Use 'async with BrowserManager()' or call launch() first.")
        return self._page

    async def screenshot(self, name: str) -> str:
        """Save a screenshot and return its path."""
        page = await self.get_page()
        path = str(SCREENSHOTS_DIR / f"{name}.png")
        await page.screenshot(path=path, full_page=True)
        console.log(f"[yellow]Screenshot saved:[/yellow] {path}")
        return path

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        console.log("[dim]Browser closed.[/dim]")

    async def wait_for_user(self, message: str = "Selesaikan CAPTCHA lalu tekan Enter...") -> None:
        """Pause automation and wait for user input (e.g., manual CAPTCHA solving)."""
        console.print(f"\n[bold yellow]⚠ PERLU AKSI MANUAL:[/bold yellow] {message}")
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, input)
        console.log("[green]Melanjutkan otomasi...[/green]")
