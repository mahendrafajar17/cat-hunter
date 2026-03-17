import os
import asyncio
from typing import Optional
from playwright.async_api import Page, TimeoutError as PlaywrightTimeout
from rich.console import Console

from .browser import BrowserManager
from .ai_solver import AISolver
from storage.models import Question, TestSession
from storage.database import Database

console = Console()

CAT_URL = "https://cat.bkn.go.id/simulasi"
LOGIN_URL = CAT_URL


class CATAgent:
    """
    Main automation agent for BKN CAT portal.

    Flow:
        login() → navigate_to_tryout() → start_test()
        → loop: scrape_question() → solve → answer_question() → next_question()
        → submit_test() → collect_results()
    """

    def __init__(self, browser: BrowserManager, db: Database) -> None:
        self.browser = browser
        self.db = db
        self.solver = AISolver()
        self.session: Optional[TestSession] = None
        self.questions: list[Question] = []

    # ------------------------------------------------------------------
    # Login
    # ------------------------------------------------------------------

    async def login(self) -> bool:
        """Verifikasi bahwa user sudah login di Chrome yang terkoneksi."""
        page = await self.browser.get_page()

        # Jika belum di halaman CAT, navigasi ke sana
        if "cat.bkn.go.id" not in page.url:
            console.log(f"[blue]Navigasi ke[/blue] {CAT_URL}")
            await page.goto(CAT_URL, wait_until="networkidle", timeout=30_000)
            await asyncio.sleep(1)

        if await self._is_logged_in(page):
            console.log("[green]Sudah login! Melanjutkan...[/green]")
            return True

        console.print("[bold red]Belum login![/bold red] Silakan login dulu di Chrome lalu jalankan ulang.")
        await self.browser.screenshot("not_logged_in")
        return False

    async def _click_login_link(self, page: Page) -> None:
        selectors = ["a:has-text('Login')", "a:has-text('Masuk')", "button:has-text('Login')"]
        for sel in selectors:
            try:
                await page.click(sel, timeout=3_000)
                await page.wait_for_load_state("networkidle")
                return
            except Exception:
                continue

    async def _fill_credentials(self, page: Page, username: str, password: str) -> None:
        # Email field (cat.bkn.go.id/simulasi uses name='email')
        await page.fill("input[name='email']", username, timeout=5_000)
        console.log("[dim]Email diisi.[/dim]")

        # Password field (cat.bkn.go.id/simulasi uses name='pass')
        await page.fill("input[name='pass']", password, timeout=5_000)
        console.log("[dim]Password diisi.[/dim]")

    async def _solve_captcha_click(self, page: Page) -> bool:
        """
        Coba klik checkbox reCAPTCHA secara otomatis.
        Berhasil jika Google tidak trigger image challenge (simple request).
        Returns True jika berhasil, False jika perlu manual.
        """
        try:
            # Tunggu iframe reCAPTCHA muncul
            await page.wait_for_selector("iframe[src*='recaptcha']", timeout=5_000)
            frame = page.frame_locator("iframe[src*='recaptcha/api2/anchor']")

            # Klik checkbox "I'm not a robot"
            checkbox = frame.locator("#recaptcha-anchor")
            await checkbox.wait_for(timeout=5_000)
            await checkbox.click()
            console.log("[cyan]reCAPTCHA checkbox diklik...[/cyan]")

            # Tunggu sebentar dan cek apakah sudah centang (tidak trigger image challenge)
            await asyncio.sleep(3)

            # Cek apakah checkbox sudah checked (aria-checked='true')
            checked = await checkbox.get_attribute("aria-checked")
            if checked == "true":
                console.log("[green]reCAPTCHA berhasil diklik otomatis![/green]")
                return True

            # Cek apakah image challenge muncul
            challenge_frame = page.frame_locator("iframe[src*='recaptcha/api2/bframe']")
            challenge = await page.query_selector("iframe[src*='recaptcha/api2/bframe']")
            if challenge:
                console.log("[yellow]Image challenge muncul, perlu solve manual.[/yellow]")
                return False

            return True
        except Exception as e:
            console.log(f"[yellow]Auto-click CAPTCHA gagal: {e}[/yellow]")
            return False

    async def _has_captcha(self, page: Page) -> bool:
        captcha_indicators = [
            ".g-recaptcha",
            "iframe[src*='recaptcha']",
            "iframe[src*='captcha']",
            "[class*='captcha']",
            "[id*='captcha']",
        ]
        for sel in captcha_indicators:
            try:
                elem = await page.query_selector(sel)
                if elem:
                    console.log("[yellow]CAPTCHA terdeteksi.[/yellow]")
                    return True
            except Exception:
                continue
        return False

    async def _submit_login(self, page: Page) -> None:
        # cat.bkn.go.id/simulasi uses button text 'LOGIN'
        await page.click("button:has-text('LOGIN')", timeout=5_000)
        console.log("[dim]Submit login.[/dim]")

    async def _is_logged_in(self, page: Page) -> bool:
        # Masih di halaman login = belum login
        try:
            still_on_login = await page.query_selector("input[name='email'], input[name='pass']")
            if still_on_login:
                return False
        except Exception:
            pass

        # Cek indikator sudah login
        logged_in_indicators = [
            "a:has-text('Logout')",
            "button:has-text('Logout')",
            "a:has-text('Keluar')",
            ".navbar-nav",
            "[class*='profile']",
            "[class*='user']",
            "text=Selamat Datang",
            "text=Dashboard",
        ]
        for sel in logged_in_indicators:
            try:
                elem = await page.query_selector(sel)
                if elem:
                    return True
            except Exception:
                continue
        return False

    # ------------------------------------------------------------------
    # Navigate to tryout/simulasi
    # ------------------------------------------------------------------

    async def navigate_to_tryout(self) -> bool:
        page = await self.browser.get_page()
        console.log("[blue]Mencari menu Simulasi/Latihan Soal...[/blue]")

        nav_selectors = [
            "a:has-text('Simulasi')",
            "a:has-text('Latihan Soal')",
            "a:has-text('Tryout')",
            "a:has-text('CAT')",
            "[href*='simulasi']",
            "[href*='latihan']",
            "[href*='tryout']",
        ]
        for sel in nav_selectors:
            try:
                await page.click(sel, timeout=3_000)
                await page.wait_for_load_state("networkidle")
                console.log(f"[green]Navigasi ke simulasi via:[/green] {sel}")
                await asyncio.sleep(1)
                return True
            except Exception:
                continue

        await self.browser.screenshot("no_tryout_menu")
        console.print("[bold red]Menu simulasi tidak ditemukan. Cek screenshot.[/bold red]")
        return False

    # ------------------------------------------------------------------
    # Start test
    # ------------------------------------------------------------------

    async def start_test(self) -> bool:
        page = await self.browser.get_page()
        console.log("[blue]Memulai sesi tes...[/blue]")

        start_selectors = [
            "button:has-text('Mulai')",
            "button:has-text('Mulai Ujian')",
            "button:has-text('Mulai Tes')",
            "a:has-text('Mulai')",
            "button:has-text('Start')",
            "input[value='Mulai']",
        ]
        for sel in start_selectors:
            try:
                await page.click(sel, timeout=3_000)
                await page.wait_for_load_state("networkidle")
                await asyncio.sleep(2)
                console.log("[green]Tes dimulai![/green]")

                # Create session record
                self.session = TestSession()
                self.db.save_session(self.session)
                return True
            except Exception:
                continue

        await self.browser.screenshot("start_test_failed")
        console.print("[bold red]Tombol mulai tidak ditemukan. Cek screenshot.[/bold red]")
        return False

    # ------------------------------------------------------------------
    # Scrape question
    # ------------------------------------------------------------------

    async def scrape_question(self, number: int) -> Optional[Question]:
        page = await self.browser.get_page()
        await asyncio.sleep(0.8)

        # Extract question text
        question_text = await self._extract_question_text(page)
        if not question_text:
            console.log(f"[yellow]Soal #{number}: teks tidak ditemukan.[/yellow]")
            await self.browser.screenshot(f"question_{number}_missing")
            return None

        # Extract options
        options = await self._extract_options(page)
        if not options:
            console.log(f"[yellow]Soal #{number}: pilihan jawaban tidak ditemukan.[/yellow]")

        category = self.solver.detect_category(question_text)
        q = Question(
            session_id=self.session.id,
            number=number,
            text=question_text,
            option_a=options.get("A", ""),
            option_b=options.get("B", ""),
            option_c=options.get("C", ""),
            option_d=options.get("D", ""),
            option_e=options.get("E", ""),
            category=category,
        )
        console.log(f"[cyan]Soal #{number}[/cyan] [{category}]: {question_text[:60]}...")
        return q

    async def _extract_question_text(self, page: Page) -> str:
        selectors = [
            ".question-text",
            ".soal",
            "[class*='question']",
            "[class*='soal']",
            ".card-body p",
            "p.lead",
            "#question",
            ".content p:first-child",
        ]
        for sel in selectors:
            try:
                elem = await page.query_selector(sel)
                if elem:
                    text = (await elem.inner_text()).strip()
                    if len(text) > 10:
                        return text
            except Exception:
                continue
        return ""

    async def _extract_options(self, page: Page) -> dict:
        options = {}

        # Strategy 1: radio buttons with labels
        try:
            radios = await page.query_selector_all("input[type='radio']")
            for radio in radios:
                label = await page.query_selector(f"label[for='{await radio.get_attribute('id')}']")
                if label:
                    text = (await label.inner_text()).strip()
                    # Detect letter prefix (A., B. etc.)
                    for letter in ["A", "B", "C", "D", "E"]:
                        if text.upper().startswith(f"{letter}.") or text.upper().startswith(f"{letter})"):
                            options[letter] = text[2:].strip()
                            break
                    else:
                        # Assign sequentially if no prefix
                        next_letter = chr(ord("A") + len(options))
                        if next_letter <= "E":
                            options[next_letter] = text
        except Exception:
            pass

        if options:
            return options

        # Strategy 2: list items with option classes
        option_selectors = [
            ".option", ".pilihan", "[class*='option']", "[class*='pilihan']",
            "li.answer", ".answer-option",
        ]
        for sel in option_selectors:
            try:
                items = await page.query_selector_all(sel)
                if items:
                    for i, item in enumerate(items[:5]):
                        text = (await item.inner_text()).strip()
                        letter = chr(ord("A") + i)
                        options[letter] = text
                    if options:
                        return options
            except Exception:
                continue

        return options

    # ------------------------------------------------------------------
    # Answer question
    # ------------------------------------------------------------------

    async def answer_question(self, page: Page, answer_letter: str) -> bool:
        """Click the option corresponding to answer_letter."""

        # Strategy 1: radio input with value matching the letter
        try:
            radios = await page.query_selector_all("input[type='radio']")
            for radio in radios:
                val = (await radio.get_attribute("value") or "").strip().upper()
                label_id = await radio.get_attribute("id")
                label_elem = await page.query_selector(f"label[for='{label_id}']") if label_id else None
                label_text = (await label_elem.inner_text()).strip() if label_elem else ""

                if val == answer_letter or label_text.upper().startswith(answer_letter):
                    await radio.click()
                    await asyncio.sleep(0.3)
                    return True
        except Exception:
            pass

        # Strategy 2: click element with text matching the letter
        try:
            candidates = await page.query_selector_all(
                f".option, .pilihan, [class*='option'], [class*='pilihan'], li"
            )
            for elem in candidates:
                text = (await elem.inner_text()).strip()
                if text.upper().startswith(f"{answer_letter}.") or text.upper().startswith(f"{answer_letter})"):
                    await elem.click()
                    await asyncio.sleep(0.3)
                    return True
        except Exception:
            pass

        console.log(f"[red]Tidak bisa klik jawaban {answer_letter}[/red]")
        return False

    async def next_question(self, page: Page) -> bool:
        selectors = [
            "button:has-text('Selanjutnya')",
            "button:has-text('Next')",
            "button:has-text('Berikutnya')",
            "a:has-text('Selanjutnya')",
            ".btn-next",
            "[class*='next']",
        ]
        for sel in selectors:
            try:
                btn = await page.query_selector(sel)
                if btn and await btn.is_enabled():
                    await btn.click()
                    await asyncio.sleep(0.5)
                    return True
            except Exception:
                continue
        return False

    # ------------------------------------------------------------------
    # Submit test
    # ------------------------------------------------------------------

    async def submit_test(self) -> bool:
        page = await self.browser.get_page()
        console.log("[blue]Submit tes...[/blue]")

        selectors = [
            "button:has-text('Selesai')",
            "button:has-text('Submit')",
            "button:has-text('Kumpulkan')",
            "button:has-text('Akhiri Ujian')",
            "a:has-text('Selesai')",
            "input[value='Selesai']",
        ]
        for sel in selectors:
            try:
                await page.click(sel, timeout=3_000)
                await asyncio.sleep(1)
                # Confirm dialog if appears
                await self._confirm_submit(page)
                await page.wait_for_load_state("networkidle", timeout=15_000)
                await asyncio.sleep(2)
                console.log("[green]Tes berhasil disubmit.[/green]")
                return True
            except Exception:
                continue

        await self.browser.screenshot("submit_failed")
        return False

    async def _confirm_submit(self, page: Page) -> None:
        confirm_selectors = [
            "button:has-text('Ya')",
            "button:has-text('OK')",
            "button:has-text('Konfirmasi')",
            ".modal button:has-text('Ya')",
            ".swal2-confirm",
        ]
        for sel in confirm_selectors:
            try:
                btn = await page.query_selector(sel)
                if btn and await btn.is_visible():
                    await btn.click()
                    await asyncio.sleep(0.5)
                    return
            except Exception:
                continue

    # ------------------------------------------------------------------
    # Collect results (kunci jawaban)
    # ------------------------------------------------------------------

    async def collect_results(self) -> None:
        page = await self.browser.get_page()
        console.log("[blue]Mengumpulkan kunci jawaban...[/blue]")

        # Try to find pembahasan/hasil page
        await self._navigate_to_pembahasan(page)
        await asyncio.sleep(2)

        # Try to collect correct answers from result page
        correct_answers = await self._scrape_correct_answers(page)

        if correct_answers:
            for q in self.questions:
                if q.number in correct_answers:
                    q.mark_ai_result(correct_answers[q.number])
                    self.db.save_question(q)
            console.log(f"[green]Kunci jawaban berhasil dikumpulkan: {len(correct_answers)} soal.[/green]")
        else:
            console.log("[yellow]Kunci jawaban tidak ditemukan di halaman hasil.[/yellow]")
            await self.browser.screenshot("results_page")

    async def _navigate_to_pembahasan(self, page: Page) -> None:
        selectors = [
            "a:has-text('Pembahasan')",
            "button:has-text('Lihat Pembahasan')",
            "a:has-text('Hasil')",
            "[href*='pembahasan']",
            "[href*='hasil']",
            "button:has-text('Detail')",
        ]
        for sel in selectors:
            try:
                await page.click(sel, timeout=3_000)
                await page.wait_for_load_state("networkidle")
                return
            except Exception:
                continue

    async def _scrape_correct_answers(self, page: Page) -> dict:
        """
        Scrape correct answers from the results/pembahasan page.
        Returns: {question_number: correct_letter}
        """
        correct = {}

        # Strategy: find highlighted/marked correct answers
        try:
            # Look for answer rows with correct indicator
            rows = await page.query_selector_all(
                ".correct-answer, .jawaban-benar, [class*='correct'], [class*='benar']"
            )
            for i, row in enumerate(rows, 1):
                text = (await row.inner_text()).strip()
                for letter in ["A", "B", "C", "D", "E"]:
                    if letter in text.upper():
                        correct[i] = letter
                        break
        except Exception:
            pass

        return correct

    # ------------------------------------------------------------------
    # Main run loop
    # ------------------------------------------------------------------

    async def run(self) -> None:
        console.rule("[bold blue]BKN CAT Agent - Mulai[/bold blue]")

        # Step 1: Login
        if not await self.login():
            return

        # Step 2: Navigate to tryout
        if not await self.navigate_to_tryout():
            return

        # Step 3: Start test
        if not await self.start_test():
            return

        page = await self.browser.get_page()
        question_number = 1

        console.rule("[bold cyan]Mengerjakan Soal[/bold cyan]")

        while True:
            # Scrape current question
            q = await self.scrape_question(question_number)
            if q is None:
                # No more questions
                break

            # Ask AI to solve
            options = q.options_as_dict()
            if options:
                ai_answer = self.solver.solve_question(q.text, options)
                q.ai_answer = ai_answer
            else:
                console.log(f"[yellow]Soal #{question_number}: tidak ada pilihan, skip.[/yellow]")
                q.ai_answer = None

            # Save question to DB
            self.db.save_question(q)
            self.questions.append(q)

            # Click answer
            if q.ai_answer:
                await self.answer_question(page, q.ai_answer)

            # Try to go to next question
            has_next = await self.next_question(page)
            if not has_next:
                console.log("[dim]Tidak ada tombol next, kemungkinan soal terakhir.[/dim]")
                break

            question_number += 1
            await asyncio.sleep(0.5)  # be human-like

        console.log(f"[green]Selesai mengerjakan {len(self.questions)} soal.[/green]")

        # Step 4: Submit
        await self.submit_test()

        # Step 5: Collect correct answers
        await self.collect_results()

        # Finalize session
        self.session.finalize(self.questions)
        self.db.save_session(self.session)

        console.rule("[bold green]Selesai[/bold green]")
        console.print(f"[bold]Total soal:[/bold] {self.session.total_questions}")
        console.print(f"[bold]AI benar:[/bold] {self.session.correct_count}")
        console.print(f"[bold]Akurasi AI:[/bold] {self.session.compute_accuracy()}%")
