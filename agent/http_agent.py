"""
BKN CAT HTTP Agent - Pure requests-based, no browser needed.

Flow:
  1. User login manual di Chrome, copy cookie 'cat' ke .env (BKN_SESSION_COOKIE)
  2. Agent verify session valid
  3. Agent fetch semua soal via goto.php (JSON API)
  4. Claude AI jawab tiap soal
  5. Agent submit jawaban via simpan_lanjut.php
  6. Ambil skor dari skor.php
"""

import os
import time
import requests
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn

from .ai_solver import AISolver
from storage.models import Question, TestSession
from storage.database import Database

console = Console()

BASE_URL = "https://cat.bkn.go.id/simulasi"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": f"{BASE_URL}/ujian.php",
    "X-Requested-With": "XMLHttpRequest",
}


class HTTPAgent:
    def __init__(self, db: Database, session_cookie: str) -> None:
        self.db = db
        self.solver = AISolver()
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.session.cookies.set("cat", session_cookie, domain="cat.bkn.go.id")
        self.test_session: TestSession = None
        self.questions: list[Question] = []
        self.start_time = time.time()

    # ------------------------------------------------------------------
    # Session & init
    # ------------------------------------------------------------------

    def verify_session(self) -> bool:
        """Cek apakah cookie masih valid (coba info.php dan ujian.php)."""
        import re
        # Coba info.php dulu
        r = self.session.get(f"{BASE_URL}/info.php")
        if "Mahendra" in r.text or "Informasi Peserta" in r.text:
            nama = re.search(r"Nama Lengkap.*?:\s*(.+?)<", r.text, re.DOTALL)
            if nama:
                console.log(f"[green]Session valid[/green] - {nama.group(1).strip()}")
            return True

        # Jika sudah di state ujian aktif, cek ujian.php / goto.php
        r2 = self.session.get(f"{BASE_URL}/ujian.php")
        console.log(f"[dim]ujian.php → {r2.status_code} url={r2.url} snippet={r2.text[:80].strip()}[/dim]")
        if "soal" in r2.text.lower() or "pk_soal" in r2.text or "goto.php" in r2.text:
            console.log("[green]Session valid[/green] - ujian sedang berjalan")
            return True

        # Coba fetch soal pertama langsung
        try:
            r3 = self.session.get(f"{BASE_URL}/goto.php", params={"GO_TO": 1})
            console.log(f"[dim]goto.php → {r3.status_code} snippet={r3.text[:80].strip()}[/dim]")
            data = r3.json()
            if "soal" in data:
                console.log("[green]Session valid[/green] - soal berhasil diambil")
                return True
        except Exception as e:
            console.log(f"[dim]goto.php error: {e}[/dim]")

        console.print("[bold red]Session tidak valid! Ambil cookie baru dari Chrome.[/bold red]")
        console.log(f"[dim]info.php snippet: {r.text[:200].strip()}[/dim]")
        return False

    def init_exam(self) -> bool:
        """Hit ujian.php untuk inisialisasi sesi ujian."""
        r = self.session.get(
            f"{BASE_URL}/ujian.php",
            headers={"Referer": f"{BASE_URL}/info.php"},
        )
        if "goto.php" in r.text or "pk_soal" in r.text:
            import re
            total = re.search(r'id="jum_soal">(\d+)', r.text)
            total_soal = int(total.group(1)) if total else 100
            console.log(f"[green]Ujian diinisialisasi.[/green] Total soal: {total_soal}")
            return True
        console.print("[bold red]Gagal inisialisasi ujian.[/bold red]")
        return False

    # ------------------------------------------------------------------
    # Fetch soal
    # ------------------------------------------------------------------

    def fetch_question(self, nomor: int) -> dict | None:
        """Ambil soal nomor N via goto.php. Return dict JSON atau None."""
        try:
            r = self.session.get(
                f"{BASE_URL}/goto.php",
                params={"GO_TO": nomor},
            )
            data = r.json()
            if "soal" in data:
                return data
        except Exception as e:
            console.log(f"[red]Gagal ambil soal #{nomor}: {e}[/red]")
        return None

    # ------------------------------------------------------------------
    # Submit jawaban
    # ------------------------------------------------------------------

    def submit_answer(self, nomor: int, pk_soal_ujian: str, pk_soal: str, jawaban: str) -> bool:
        """Submit jawaban soal via simpan_lanjut.php."""
        waktu = int(time.time() - self.start_time)
        try:
            r = self.session.post(
                f"{BASE_URL}/simpan_lanjut.php",
                data={
                    "NO_URUT": nomor,
                    "PK_SOAL_UJIAN": pk_soal_ujian,
                    "PK_SOAL": pk_soal,
                    "JWB": jawaban,
                    "waktu": waktu,
                },
            )
            return r.status_code == 200
        except Exception as e:
            console.log(f"[red]Gagal submit jawaban #{nomor}: {e}[/red]")
            return False

    # ------------------------------------------------------------------
    # Ambil skor & kunci jawaban
    # ------------------------------------------------------------------

    def fetch_score(self) -> dict:
        """Ambil halaman skor setelah ujian selesai."""
        try:
            r = self.session.get(f"{BASE_URL}/skor.php")
            import re
            # Coba extract skor dari halaman
            score = re.search(r"(\d+(?:\.\d+)?)\s*(?:poin|point|skor|nilai)", r.text, re.IGNORECASE)
            console.log(f"[cyan]Skor page status: {r.status_code}[/cyan]")
            return {"raw": r.text[:2000], "score": score.group(1) if score else "0"}
        except Exception as e:
            console.log(f"[red]Gagal ambil skor: {e}[/red]")
            return {}

    # ------------------------------------------------------------------
    # Main run
    # ------------------------------------------------------------------

    def run(self) -> None:
        console.rule("[bold blue]BKN CAT HTTP Agent[/bold blue]")

        # 1. Verify session
        if not self.verify_session():
            return

        # 2. Init exam
        if not self.init_exam():
            return

        # 3. Buat session DB
        self.test_session = TestSession()
        self.db.save_session(self.test_session)

        # 4. Fetch soal pertama untuk tahu total
        first = self.fetch_question(1)
        if not first:
            console.print("[red]Tidak bisa ambil soal pertama.[/red]")
            return

        # Coba detect jumlah soal (default 100)
        total_soal = 100
        console.log(f"[cyan]Total soal: {total_soal}[/cyan]")

        # 5. Loop semua soal
        console.rule("[bold cyan]Mengerjakan Soal[/bold cyan]")
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total}"),
            console=console,
        ) as progress:
            task = progress.add_task("Mengerjakan...", total=total_soal)

            for nomor in range(1, total_soal + 1):
                # Ambil soal (soal 1 sudah di-fetch, skip re-fetch)
                data = first if nomor == 1 else self.fetch_question(nomor)
                if not data:
                    progress.advance(task)
                    continue

                # Buat Question object
                q = Question(
                    session_id=self.test_session.id,
                    number=nomor,
                    text=data.get("soal", ""),
                    option_a=data.get("pil_a", ""),
                    option_b=data.get("pil_b", ""),
                    option_c=data.get("pil_c", ""),
                    option_d=data.get("pil_d", ""),
                    option_e=data.get("pil_e", ""),
                    category=data.get("grp_soal", "UNKNOWN"),
                )

                pk_soal_ujian = data.get("pk_soal_ujian", "")
                pk_soal = data.get("pk_soal", "")

                # AI solve
                options = q.options_as_dict()
                ai_answer = self.solver.solve_question(q.text, options) if options else "A"
                q.ai_answer = ai_answer

                # Save soal
                self.db.save_question(q)
                self.questions.append(q)

                # Submit jawaban
                self.submit_answer(nomor, pk_soal_ujian, pk_soal, ai_answer)

                progress.update(task, advance=1, description=f"[{q.category}] Soal #{nomor}")
                time.sleep(0.3)  # jangan terlalu cepat

        console.log(f"[green]Selesai mengerjakan {len(self.questions)} soal.[/green]")

        # 6. Ambil skor
        console.rule("[bold cyan]Mengambil Skor[/bold cyan]")
        score_data = self.fetch_score()
        score = float(score_data.get("score", 0))

        # 7. Finalize session
        self.test_session.score = score
        self.test_session.finalize(self.questions)
        self.db.save_session(self.test_session)

        console.rule("[bold green]Selesai[/bold green]")
        console.print(f"[bold]Total soal    :[/bold] {self.test_session.total_questions}")
        console.print(f"[bold]Skor          :[/bold] {score}")
        console.print(f"[bold]Session ID    :[/bold] {self.test_session.id}")
        console.print(f"\n[dim]Export: python main.py export[/dim]")
