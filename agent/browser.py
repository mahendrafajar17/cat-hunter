import os
import asyncio
from pathlib import Path
from typing import Optional
from playwright.async_api import async_playwright, Browser, Page, BrowserContext
from rich.console import Console

console = Console()

SCREENSHOTS_DIR = Path(__file__).parent.parent / "screenshots"

# Port remote debugging Chrome (jalankan Chrome dengan --remote-debugging-port=9222)
CDP_URL = os.getenv("CHROME_CDP_URL", "http://127.0.0.1:9222")


class BrowserManager:
    """
    Connect ke Google Chrome yang sudah berjalan via CDP (remote debugging).

    Cara pakai:
      1. Tutup semua Chrome
      2. Jalankan: open -a "Google Chrome" --args --remote-debugging-port=9222
      3. Login manual di cat.bkn.go.id
      4. Jalankan agent
    """

    def __init__(self, headless: Optional[bool] = None) -> None:
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._page: Optional[Page] = None

    async def __aenter__(self) -> "BrowserManager":
        await self.launch()
        return self

    async def __aexit__(self, *_) -> None:
        await self.close()

    async def launch(self) -> None:
        SCREENSHOTS_DIR.mkdir(exist_ok=True)
        self._playwright = await async_playwright().start()

        console.log(f"[blue]Connecting ke Chrome via CDP:[/blue] {CDP_URL}")
        try:
            self._browser = await self._playwright.chromium.connect_over_cdp(CDP_URL)
        except Exception as e:
            console.print(f"\n[bold red]Gagal connect ke Chrome![/bold red]")
            console.print("[yellow]Pastikan Chrome sudah dibuka dengan perintah:[/yellow]")
            console.print('[bold]open -a "Google Chrome" --args --remote-debugging-port=9222[/bold]\n')
            raise

        # Ambil tab yang sedang aktif (yang ada cat.bkn.go.id)
        context = self._browser.contexts[0]
        pages = context.pages

        # Cari tab cat.bkn.go.id, kalau tidak ada ambil tab pertama
        cat_page = None
        for p in pages:
            if "cat.bkn.go.id" in p.url:
                cat_page = p
                break

        self._page = cat_page or (pages[0] if pages else await context.new_page())
        console.log(f"[green]Connected![/green] Tab aktif: {self._page.url}")

    async def get_page(self) -> Page:
        if self._page is None:
            raise RuntimeError("Browser belum di-launch.")
        return self._page

    async def screenshot(self, name: str) -> str:
        page = await self.get_page()
        path = str(SCREENSHOTS_DIR / f"{name}.png")
        await page.screenshot(path=path, full_page=True)
        console.log(f"[yellow]Screenshot:[/yellow] {path}")
        return path

    async def close(self) -> None:
        # Jangan close browser Chrome-nya, hanya disconnect Playwright
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        console.log("[dim]Playwright disconnected.[/dim]")

    async def wait_for_user(self, message: str) -> None:
        console.print(f"\n[bold yellow]⚠ AKSI MANUAL:[/bold yellow] {message}")
        page = await self.get_page()
        await page.pause()
        console.log("[green]Melanjutkan...[/green]")
