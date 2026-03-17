"""
BKN CAT Selenium Agent
- Pakai undetected-chromedriver + Chrome profile asli
- Auto-fill kredensial dari .env (BKN_USERNAME, BKN_PASSWORD)
- Auto-click reCAPTCHA checkbox (lebih mudah lolos dengan Chrome profile)
- Manual fallback jika muncul image challenge (timeout 120s)
- Setelah login, ambil cookie → HTTP agent kerjakan soal
- Support repeat: jalankan N kali berturut-turut
"""

import os
import time
import shutil
import tempfile
from pathlib import Path

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from rich.console import Console

from agent.http_agent import HTTPAgent
from storage.database import Database

console = Console()

CHROME_PROFILE_SRC = str(Path.home() / "Library/Application Support/Google/Chrome")
CHROME_PROFILE_NAME = os.getenv("CHROME_PROFILE", "Profile 9")
LOGIN_URL = "https://cat.bkn.go.id/simulasi/"
USERNAME = os.getenv("BKN_USERNAME", "")
PASSWORD = os.getenv("BKN_PASSWORD", "")


class SeleniumAgent:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.driver: uc.Chrome = None
        self._tmp_dir: str = None

    # ------------------------------------------------------------------
    # Browser lifecycle
    # ------------------------------------------------------------------

    # Subfolder yang di-skip saat copy profile (besar, tidak perlu)
    _SKIP_DIRS = {
        "Cache", "Code Cache", "GPUCache", "DawnGraphiteCache", "DawnWebGPUCache",
        "ShaderCache", "CacheStorage", "Service Worker", "IndexedDB",
        "blob_storage", "databases", "File System", "VideoDecodeStats",
        "thumbnails", "Thumbnails", "Network",
    }

    @classmethod
    def _copy_profile(cls, src: Path, dst: Path) -> None:
        """Copy Chrome profile, skip folder cache besar."""
        dst.mkdir(parents=True, exist_ok=True)
        for item in src.iterdir():
            if item.is_dir() and item.name in cls._SKIP_DIRS:
                continue
            dest_item = dst / item.name
            if item.is_dir():
                shutil.copytree(str(item), str(dest_item), dirs_exist_ok=True)
            else:
                shutil.copy2(str(item), str(dest_item))

    @staticmethod
    def cleanup_old_temp_dirs() -> None:
        """Hapus sisa temp dir chrome_cat_ dari run sebelumnya."""
        tmp_base = Path(tempfile.gettempdir())
        removed = 0
        for d in tmp_base.glob("chrome_cat_*"):
            try:
                shutil.rmtree(d, ignore_errors=True)
                removed += 1
            except Exception:
                pass
        if removed:
            console.log(f"[dim]Cleaned up {removed} temp dir lama.[/dim]")

    def _launch_browser(self) -> uc.Chrome:
        console.log(f"[blue]Menyalin Chrome profile '{CHROME_PROFILE_NAME}' (skip cache)...[/blue]")
        self._tmp_dir = tempfile.mkdtemp(prefix="chrome_cat_")
        src = Path(CHROME_PROFILE_SRC) / CHROME_PROFILE_NAME
        dst = Path(self._tmp_dir) / CHROME_PROFILE_NAME
        self._copy_profile(src, dst)
        size_mb = sum(f.stat().st_size for f in Path(self._tmp_dir).rglob("*") if f.is_file()) / 1024 / 1024
        console.log(f"[dim]Profile copy size: {size_mb:.0f} MB[/dim]")

        # Patch Preferences: matikan password manager & leak detection popup
        import json as _json
        prefs_path = dst / "Preferences"
        if prefs_path.exists():
            try:
                prefs = _json.loads(prefs_path.read_text(encoding="utf-8"))
                prefs.setdefault("credentials_enable_service", False)
                prefs.setdefault("profile", {})
                prefs["profile"]["password_manager_enabled"] = False
                prefs["profile"]["password_manager_leak_detection"] = False
                prefs.setdefault("passwords", {})
                prefs["passwords"]["leak_detection_enabled"] = False
                prefs_path.write_text(_json.dumps(prefs), encoding="utf-8")
                console.log("[dim]Password manager popup dimatikan via Preferences.[/dim]")
            except Exception as e:
                console.log(f"[dim]Gagal patch Preferences: {e}[/dim]")

        opts = uc.ChromeOptions()
        opts.add_argument(f"--user-data-dir={self._tmp_dir}")
        opts.add_argument(f"--profile-directory={CHROME_PROFILE_NAME}")
        opts.add_argument("--no-first-run")
        opts.add_argument("--no-default-browser-check")
        opts.add_argument("--disable-blink-features=AutomationControlled")
        # Matikan popup password Chrome
        opts.add_argument("--disable-save-password-bubble")
        opts.add_argument("--password-store=basic")
        opts.add_experimental_option("prefs", {
            "credentials_enable_service": False,
            "profile.password_manager_enabled": False,
            "profile.password_manager_leak_detection": False,
        })

        console.log("[blue]Membuka Chrome dengan undetected-chromedriver...[/blue]")
        chrome_bin = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        # Deteksi versi Chrome otomatis
        import subprocess as _sp
        ver_out = _sp.check_output([chrome_bin, "--version"], stderr=_sp.DEVNULL).decode()
        major = int(ver_out.strip().split()[-1].split(".")[0])
        console.log(f"[dim]Chrome version: {major}[/dim]")
        driver = uc.Chrome(
            options=opts,
            use_subprocess=True,
            browser_executable_path=chrome_bin,
            version_main=major,
        )
        return driver

    def _close_browser(self) -> None:
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass
        finally:
            self.driver = None

        # Bersihkan temp dir
        if self._tmp_dir:
            try:
                shutil.rmtree(self._tmp_dir, ignore_errors=True)
            except Exception:
                pass
            self._tmp_dir = None

    # ------------------------------------------------------------------
    # Login flow
    # ------------------------------------------------------------------

    def _fill_credentials(self) -> bool:
        """Isi email dan password dari .env, return True jika berhasil."""
        if not USERNAME or not PASSWORD:
            console.log("[yellow]BKN_USERNAME/BKN_PASSWORD tidak ada di .env — skip auto-fill.[/yellow]")
            return False
        try:
            wait = WebDriverWait(self.driver, 15)
            email_field = wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='email'], input[name='username'], input[name='email']"))
            )
            email_field.clear()
            email_field.send_keys(USERNAME)

            pass_field = self.driver.find_element(By.CSS_SELECTOR, "input[type='password'], input[name='pass'], input[name='password']")
            pass_field.clear()
            pass_field.send_keys(PASSWORD)

            console.log("[green]Kredensial diisi otomatis.[/green]")
            return True
        except Exception as e:
            console.log(f"[yellow]Gagal auto-fill kredensial: {e}[/yellow]")
            return False

    def _try_click_captcha(self) -> bool:
        """
        Coba click checkbox reCAPTCHA.
        Return True jika checkbox tercentang (tidak perlu image challenge).
        """
        try:
            # Cari iframe reCAPTCHA
            iframes = self.driver.find_elements(By.CSS_SELECTOR, "iframe[src*='recaptcha']")
            if not iframes:
                return False

            self.driver.switch_to.frame(iframes[0])
            checkbox = WebDriverWait(self.driver, 5).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, ".recaptcha-checkbox-border, #recaptcha-anchor"))
            )
            checkbox.click()
            time.sleep(2)

            # Cek apakah sudah centang
            try:
                checked = self.driver.find_element(By.CSS_SELECTOR, ".recaptcha-checkbox[aria-checked='true']")
                if checked:
                    console.log("[green]reCAPTCHA tercentang otomatis![/green]")
                    self.driver.switch_to.default_content()
                    return True
            except Exception:
                pass

            self.driver.switch_to.default_content()
            return False
        except Exception as e:
            try:
                self.driver.switch_to.default_content()
            except Exception:
                pass
            console.log(f"[yellow]Auto-click CAPTCHA gagal: {e}[/yellow]")
            return False

    def _wait_captcha_manual(self, timeout: int = 120) -> bool:
        """Tunggu user selesaikan image challenge CAPTCHA secara manual."""
        console.print(f"\n[bold yellow]CAPTCHA muncul — selesaikan di browser (timeout {timeout}s)...[/bold yellow]")
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(2)
            try:
                # Cek apakah ada token reCAPTCHA (artinya sudah solve)
                token = self.driver.execute_script(
                    "return document.querySelector('[name=\"g-recaptcha-response\"]') "
                    "&& document.querySelector('[name=\"g-recaptcha-response\"]').value"
                )
                if token:
                    console.log("[green]CAPTCHA diselesaikan user![/green]")
                    return True

                # Atau cek checkbox sudah centang
                iframes = self.driver.find_elements(By.CSS_SELECTOR, "iframe[src*='recaptcha']")
                if iframes:
                    self.driver.switch_to.frame(iframes[0])
                    try:
                        checked = self.driver.find_element(By.CSS_SELECTOR, ".recaptcha-checkbox[aria-checked='true']")
                        if checked:
                            self.driver.switch_to.default_content()
                            console.log("[green]CAPTCHA checkbox centang.[/green]")
                            return True
                    except Exception:
                        pass
                    self.driver.switch_to.default_content()

                # Cek apakah sudah redirect ke halaman berikutnya (login sukses)
                url = self.driver.current_url
                if "info.php" in url or "ujian.php" in url:
                    return True

            except Exception:
                try:
                    self.driver.switch_to.default_content()
                except Exception:
                    pass

        console.print("[bold red]Timeout CAPTCHA.[/bold red]")
        return False

    def _click_login_button(self) -> bool:
        """Klik tombol login setelah CAPTCHA selesai."""
        try:
            btn = self.driver.find_element(
                By.CSS_SELECTOR,
                "button[type='submit'], input[type='submit'], .btn-login, #btnLogin"
            )
            btn.click()
            console.log("[green]Tombol login diklik.[/green]")
            return True
        except Exception as e:
            console.log(f"[yellow]Gagal klik tombol login: {e}[/yellow]")
            return False

    def _wait_until_logged_in(self, timeout: int = 30) -> bool:
        """Tunggu redirect ke info.php setelah login berhasil."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(1)
            try:
                url = self.driver.current_url
                if "info.php" in url or "ujian.php" in url:
                    console.log(f"[green]Login berhasil![/green] URL: {url}")
                    return True
            except Exception:
                pass
        return False

    def _dismiss_popups(self) -> None:
        """Tutup popup (ganti password, notifikasi, dll) jika ada."""
        try:
            # Debug: print semua modal/popup yang visible
            modals = self.driver.find_elements(By.CSS_SELECTOR, ".modal.show, .modal.in, .swal2-container, .swal-overlay")
            for m in modals:
                console.log(f"[dim]Popup terdeteksi: {m.get_attribute('outerHTML')[:300]}[/dim]")

            # Coba ESC dulu
            from selenium.webdriver.common.keys import Keys
            try:
                self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
                time.sleep(0.5)
            except Exception:
                pass

            # Coba semua tombol close/dismiss/skip
            for sel in [
                # Bootstrap modal close
                ".modal.show .close", ".modal.in .close",
                ".modal.show [data-dismiss='modal']", ".modal.in [data-dismiss='modal']",
                ".modal.show .btn-secondary", ".modal.show .btn-default",
                # SweetAlert
                ".swal2-deny", ".swal2-cancel", ".swal-button--cancel",
                # Generic
                "button[onclick*='gantiPassword']", "#modalGantiPassword .close",
                "#modalPassword .close", ".modal-footer .btn-default",
            ]:
                btns = self.driver.find_elements(By.CSS_SELECTOR, sel)
                for btn in btns:
                    try:
                        if btn.is_displayed():
                            btn.click()
                            console.log(f"[dim]Popup ditutup via: {sel}[/dim]")
                            time.sleep(0.5)
                    except Exception:
                        pass
        except Exception:
            pass

    def _click_mulai_ujian(self) -> bool:
        """Klik tombol Mulai Ujian dan tunggu redirect ke ujian.php."""
        # Dismiss popup dulu sebelum klik
        self._dismiss_popups()
        time.sleep(1)

        # Print semua button di halaman untuk debug
        try:
            buttons = self.driver.find_elements(By.CSS_SELECTOR, "button, input[type='button'], a.btn")
            console.log(f"[dim]Buttons di halaman: {[b.get_attribute('outerHTML')[:80] for b in buttons[:5]]}[/dim]")
        except Exception:
            pass

        try:
            wait = WebDriverWait(self.driver, 15)
            btn = wait.until(EC.element_to_be_clickable((By.ID, "btnMulai")))
            btn.click()
            console.log("[green]Tombol 'Mulai Ujian' diklik.[/green]")
            time.sleep(2)

            # Mungkin ada dialog konfirmasi (SweetAlert / Bootstrap modal)
            for conf_sel in [
                ".swal2-confirm", ".swal-button--confirm", "button.confirm",
                ".modal-footer .btn-primary", ".modal .btn-ok",
                "button[onclick*='lanjut']", "button[onclick*='ok']",
            ]:
                try:
                    conf = WebDriverWait(self.driver, 3).until(
                        EC.element_to_be_clickable((By.CSS_SELECTOR, conf_sel))
                    )
                    conf.click()
                    console.log(f"[dim]Dialog konfirmasi diklik: {conf_sel}[/dim]")
                    time.sleep(1)
                    break
                except Exception:
                    pass

            # Tunggu ujian.php
            WebDriverWait(self.driver, 20).until(
                lambda d: "ujian.php" in d.current_url
            )
            console.log("[green]Halaman ujian terbuka.[/green]")
            return True
        except Exception as e:
            console.log(f"[yellow]Gagal klik Mulai Ujian: {e}[/yellow]")
            return False

    def _get_cookie(self) -> str:
        """Ambil nilai cookie 'cat' dari browser."""
        try:
            cookies = {c["name"]: c["value"] for c in self.driver.get_cookies()}
            return cookies.get("cat", "")
        except Exception:
            return ""

    # ------------------------------------------------------------------
    # Single run
    # ------------------------------------------------------------------

    def _run_once(self, run_number: int) -> bool:
        """
        Jalankan satu sesi: login → mulai ujian → HTTP agent.
        Return True jika berhasil.
        """
        console.rule(f"[bold blue]Run #{run_number}[/bold blue]")

        # 1. Launch browser
        try:
            self.driver = self._launch_browser()
        except Exception as e:
            console.print(f"[bold red]Gagal buka browser: {e}[/bold red]")
            self._close_browser()  # cleanup temp dir meski browser gagal launch
            return False

        try:
            # 2. Buka halaman login
            console.log(f"[blue]Navigasi ke {LOGIN_URL}[/blue]")
            self.driver.get(LOGIN_URL)
            time.sleep(3)

            # Switch ke window/tab aktif terbaru
            handles = self.driver.window_handles
            if handles:
                self.driver.switch_to.window(handles[-1])

            # Jika sudah login (ada cookie dari profile), langsung ke info.php
            cookie = self._get_cookie()
            url = self.driver.current_url
            already_logged = "info.php" in url or "ujian.php" in url

            if not already_logged or not cookie:
                # 3. Auto-fill kredensial
                self._fill_credentials()
                time.sleep(1)

                # 4. Auto-click CAPTCHA
                captcha_ok = self._try_click_captcha()
                if not captcha_ok:
                    # Tunggu manual
                    captcha_ok = self._wait_captcha_manual(timeout=120)
                    if not captcha_ok:
                        console.print("[red]CAPTCHA tidak diselesaikan, skip run ini.[/red]")
                        return False

                # 5. Klik login
                self._click_login_button()

                # 6. Tunggu login sukses
                if not self._wait_until_logged_in(timeout=30):
                    # Mungkin user sudah handle, cek manual
                    console.print("[yellow]Login belum terdeteksi, tunggu 30 detik lagi...[/yellow]")
                    if not self._wait_until_logged_in(timeout=30):
                        console.print("[red]Login gagal, skip run ini.[/red]")
                        return False

            # 7. Dismiss popup dulu (ganti password, dll), lalu Mulai Ujian
            time.sleep(2)
            self._dismiss_popups()
            time.sleep(1)

            if "info.php" in self.driver.current_url:
                if not self._click_mulai_ujian():
                    console.print("[yellow]Mulai Ujian gagal auto-klik — tunggu user klik manual (60s)...[/yellow]")
                    deadline = time.time() + 60
                    while time.time() < deadline:
                        time.sleep(1)
                        if "ujian.php" in self.driver.current_url:
                            break
                    else:
                        console.print("[red]Ujian tidak dimulai, skip run ini.[/red]")
                        return False

            # 8. Kerjakan soal dalam browser (session tetap valid)
            console.rule("[bold cyan]Mengerjakan Soal (via Browser)[/bold cyan]")
            self._run_exam_in_browser(run_number)

        finally:
            # 9. Tutup browser
            self._close_browser()

        return True

    def _fetch_question_js(self, nomor: int) -> dict | None:
        """Fetch soal via fetch() async di dalam browser session."""
        import json
        try:
            result = self.driver.execute_async_script(f"""
                var done = arguments[arguments.length - 1];
                fetch('/simulasi/goto.php?GO_TO={nomor}', {{
                    credentials: 'include',
                    headers: {{'X-Requested-With': 'XMLHttpRequest'}}
                }})
                    .then(function(r) {{ return r.text(); }})
                    .then(function(t) {{ done(t); }})
                    .catch(function(e) {{ done('FETCH_ERR:' + e.toString()); }});
            """)
            if nomor == 1:
                console.log(f"[dim]goto.php raw response (soal #1): {repr(result[:200])}[/dim]")
            if not result or result.startswith('FETCH_ERR'):
                return None
            data = json.loads(result)
            if "soal" in data:
                return data
        except Exception as e:
            if nomor == 1:
                console.log(f"[red]Gagal fetch soal #{nomor}: {e} | raw={repr(result[:100]) if 'result' in dir() else 'N/A'}[/red]")
        return None

    def _submit_answer_js(self, nomor: int, pk_soal_ujian: str, pk_soal: str, jawaban: str, waktu: int) -> bool:
        """Submit jawaban via fetch() async di dalam browser session."""
        try:
            result = self.driver.execute_async_script(f"""
                var done = arguments[arguments.length - 1];
                var body = new URLSearchParams();
                body.append('NO_URUT', '{nomor}');
                body.append('PK_SOAL_UJIAN', '{pk_soal_ujian}');
                body.append('PK_SOAL', '{pk_soal}');
                body.append('JWB', '{jawaban}');
                body.append('waktu', '{waktu}');
                fetch('/simulasi/simpan_lanjut.php', {{
                    method: 'POST',
                    credentials: 'include',
                    body: body
                }})
                    .then(function(r) {{ done(r.status); }})
                    .catch(function(e) {{ done(0); }});
            """)
            return result == 200
        except Exception as e:
            console.log(f"[red]Gagal submit soal #{nomor}: {e}[/red]")
            return False

    def _debug_goto(self) -> None:
        """Debug: navigate langsung ke goto.php dan print hasilnya."""
        try:
            self.driver.get("https://cat.bkn.go.id/simulasi/goto.php?GO_TO=1")
            time.sleep(2)
            body = self.driver.find_element(By.TAG_NAME, "body").text
            console.log(f"[cyan]goto.php direct navigate response:[/cyan] {repr(body[:300])}")
            # Kembali ke ujian.php
            self.driver.get("https://cat.bkn.go.id/simulasi/ujian.php")
            time.sleep(2)
        except Exception as e:
            console.log(f"[red]debug goto error: {e}[/red]")

    def _read_question_from_dom(self) -> dict | None:
        """Baca soal yang sedang tampil di halaman via DOM."""
        try:
            data = self.driver.execute_script("""
                function txt(sel) {
                    var el = document.querySelector(sel);
                    return el ? el.innerText.trim() : '';
                }
                function html(sel) {
                    var el = document.querySelector(sel);
                    return el ? el.innerHTML.trim() : '';
                }
                // Nomor soal
                var noEl = document.querySelector('#no_soal, .no-soal, [id*="nomor"]');
                var no = noEl ? parseInt(noEl.innerText) : 0;

                // Teks soal
                var soalEl = document.querySelector('#txtSoal, #soal, .soal, #pertanyaan, .question-text');
                var soal = soalEl ? soalEl.innerText.trim() : '';

                // Pilihan jawaban
                var opts = {};
                var labels = ['A','B','C','D','E'];
                // Coba selector radio/label
                var inputs = document.querySelectorAll('input[type="radio"]');
                inputs.forEach(function(inp, i) {
                    var lbl = document.querySelector('label[for="' + inp.id + '"]')
                           || inp.closest('label')
                           || inp.parentElement;
                    if (lbl && i < 5) opts[labels[i]] = lbl.innerText.replace(/^[A-E][.)\\s]+/, '').trim();
                });

                // Fallback: label_a, label_b, dst
                if (Object.keys(opts).length === 0) {
                    ['label_a','label_b','label_c','label_d','label_e'].forEach(function(id, i) {
                        var el = document.querySelector('#'+id);
                        if (el) opts[labels[i]] = el.innerText.trim();
                    });
                }
                // Fallback 2: pil_a, pil_b dst
                if (Object.keys(opts).length === 0) {
                    ['pil_a','pil_b','pil_c','pil_d','pil_e'].forEach(function(id, i) {
                        var el = document.querySelector('#'+id+', .'+id);
                        if (el) opts[labels[i]] = el.innerText.trim();
                    });
                }

                // Kategori
                var katEl = document.querySelector('#kategori, .kategori, #grp_soal, [id*="kategori"]');
                var kat = katEl ? katEl.innerText.trim() : 'UNKNOWN';

                return {no: no, soal: soal, opts: opts, kategori: kat, url: window.location.href};
            """)
            return data
        except Exception as e:
            console.log(f"[red]Gagal baca DOM: {e}[/red]")
            return None

    def _click_answer(self, answer_letter: str) -> bool:
        """Klik pilihan jawaban di halaman."""
        try:
            # Coba berbagai selector untuk opsi jawaban
            selectors = [
                f"#pilihan_{answer_letter}",
                f"input[type='radio'][value='{answer_letter}']",
                f"input[type='radio'][id*='{answer_letter.lower()}']",
                f"label[for='pilihan_{answer_letter}']",
                f"#pil_{answer_letter.lower()}",
                f"[data-pil='{answer_letter}']",
                f"[onclick*=\"'{answer_letter}'\"]",
            ]
            for sel in selectors:
                els = self.driver.find_elements(By.CSS_SELECTOR, sel)
                for el in els:
                    if el.is_displayed():
                        self.driver.execute_script("arguments[0].click();", el)
                        return True

            # Fallback: radio inputs by index (A=0, B=1, dst)
            idx = ord(answer_letter) - ord('A')
            radios = self.driver.find_elements(By.CSS_SELECTOR, "input[type='radio']")
            if idx < len(radios):
                self.driver.execute_script("arguments[0].click();", radios[idx])
                return True
        except Exception as e:
            console.log(f"[yellow]Gagal klik jawaban {answer_letter}: {e}[/yellow]")
        return False

    def _click_next(self) -> bool:
        """Klik tombol Selanjutnya/Simpan & Lanjut."""
        try:
            for sel in [
                "#btnSimpan",
                "#btnSimpanLanjut", "#btnLanjut", "#btnNext",
                "button[onclick*='simpan']", "button[onclick*='lanjut']",
                "[id*='simpan']", "[id*='lanjut']",
            ]:
                try:
                    el = self.driver.find_element(By.CSS_SELECTOR, sel)
                    if el.is_displayed():
                        self.driver.execute_script("arguments[0].click();", el)
                        return True
                except Exception:
                    pass

            # XPath fallback: cari tombol dengan teks Lanjut/Next/Simpan
            for xpath in [
                "//*[contains(text(),'Lanjut') and (self::button or self::input or self::a)]",
                "//*[contains(text(),'Simpan') and (self::button or self::input or self::a)]",
            ]:
                try:
                    el = self.driver.find_element(By.XPATH, xpath)
                    if el.is_displayed():
                        self.driver.execute_script("arguments[0].click();", el)
                        return True
                except Exception:
                    pass
        except Exception as e:
            console.log(f"[yellow]Gagal klik next: {e}[/yellow]")
        return False

    def _run_exam_in_browser(self, run_number: int) -> None:
        """Loop semua soal via full Selenium DOM interaction."""
        from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
        from storage.models import Question, TestSession
        from agent.ai_solver import AISolver
        import re

        solver = AISolver()
        test_session = TestSession()
        self.db.save_session(test_session)

        time.sleep(2)
        # Debug: cari semua tombol di halaman ujian
        try:
            btns = self.driver.execute_script("""
                var els = document.querySelectorAll('button, input[type=button], input[type=submit], a.btn');
                return Array.from(els).map(function(e){ return e.outerHTML.substring(0,150); });
            """)
            console.log(f"[cyan]Buttons di ujian.php: {btns}[/cyan]")
        except Exception as e:
            console.log(f"[red]debug btn error: {e}[/red]")

        questions = []
        total_soal = 100
        nomor = 1

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total}"),
        ) as progress:
            task = progress.add_task("Mengerjakan...", total=total_soal)

            while nomor <= total_soal:
                time.sleep(0.5)
                dom = self._read_question_from_dom()

                if not dom or not dom.get("soal"):
                    console.log(f"[yellow]Soal #{nomor} tidak terbaca dari DOM, skip.[/yellow]")
                    nomor += 1
                    progress.advance(task)
                    continue

                opts = dom.get("opts", {})
                q = Question(
                    session_id=test_session.id,
                    number=nomor,
                    text=dom["soal"],
                    option_a=opts.get("A", ""),
                    option_b=opts.get("B", ""),
                    option_c=opts.get("C", ""),
                    option_d=opts.get("D", ""),
                    option_e=opts.get("E", ""),
                    category=dom.get("kategori", "UNKNOWN"),
                )

                ai_answer = solver.solve_question(q.text, q.options_as_dict()) if opts else "A"
                q.ai_answer = ai_answer

                self.db.save_question(q)
                questions.append(q)

                # Klik jawaban
                self._click_answer(ai_answer)
                time.sleep(0.3)

                # Klik next
                clicked = self._click_next()
                if not clicked:
                    console.log(f"[yellow]Tombol next tidak ditemukan di soal #{nomor}[/yellow]")

                progress.update(task, advance=1, description=f"[{q.category}] Soal #{nomor} → {ai_answer}")
                nomor += 1
                time.sleep(0.3)

                # Cek apakah sudah di halaman skor/selesai
                try:
                    if "skor.php" in self.driver.current_url or "selesai" in self.driver.current_url:
                        console.log("[green]Halaman skor/selesai terdeteksi.[/green]")
                        break
                except Exception:
                    pass

        console.log(f"[green]Selesai mengerjakan {len(questions)} soal.[/green]")

        # Ambil skor detail dari skor.php
        score = score_twk = score_tiu = score_tkp = 0.0
        try:
            self.driver.get("https://cat.bkn.go.id/simulasi/skor.php")
            time.sleep(2)
            skor_text = self.driver.find_element(By.TAG_NAME, "body").text
            console.log(f"[dim]skor.php text: {skor_text[:500]}[/dim]")

            def _parse(pattern):
                m = re.search(pattern, skor_text, re.IGNORECASE)
                return float(m.group(1)) if m else 0.0

            # Total skor
            score = _parse(r"(?:total|jumlah|skor\s+akhir)[^\d]*(\d+(?:\.\d+)?)")
            if not score:
                score = _parse(r"(\d+(?:\.\d+)?)\s*(?:poin|point|nilai)")

            # Per kategori
            score_twk = _parse(r"TWK[^\d]*(\d+(?:\.\d+)?)")
            score_tiu = _parse(r"TIU[^\d]*(\d+(?:\.\d+)?)")
            score_tkp = _parse(r"TKP[^\d]*(\d+(?:\.\d+)?)")

            console.log(f"[cyan]Skor → Total:{score} TWK:{score_twk} TIU:{score_tiu} TKP:{score_tkp}[/cyan]")
        except Exception as e:
            console.log(f"[yellow]Gagal ambil skor: {e}[/yellow]")

        test_session.score = score
        test_session.score_twk = score_twk
        test_session.score_tiu = score_tiu
        test_session.score_tkp = score_tkp
        test_session.finalize(questions)
        self.db.save_session(test_session)

        console.rule("[bold green]Selesai[/bold green]")
        console.print(f"[bold]Total soal    :[/bold] {test_session.total_questions}")
        console.print(f"[bold]Skor          :[/bold] {score}")
        console.print(f"[bold]Session ID    :[/bold] {test_session.id}")
        console.print(f"\n[dim]Export: python main.py export[/dim]")

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(self, repeat: int = 1, delay_between: int = 10) -> None:
        """
        Jalankan agent sebanyak `repeat` kali.
        `delay_between`: detik jeda antar run.
        """
        console.rule("[bold magenta]BKN CAT Selenium Agent[/bold magenta]")
        console.print(f"[cyan]Total run: {repeat}x[/cyan]\n")
        # Bersihkan sisa temp dir dari run sebelumnya
        self.cleanup_old_temp_dirs()

        success = 0
        for i in range(1, repeat + 1):
            ok = self._run_once(i)
            if ok:
                success += 1

            if i < repeat:
                console.print(f"\n[dim]Jeda {delay_between} detik sebelum run berikutnya...[/dim]")
                time.sleep(delay_between)

        console.rule("[bold green]Selesai[/bold green]")
        console.print(f"[bold]Run berhasil: {success}/{repeat}[/bold]")
        console.print("[dim]Lihat hasil: python main.py stats[/dim]")
