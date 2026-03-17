#!/usr/bin/env python3
"""
BKN CAT Agent - CLI entry point

Usage:
  python main.py run            # Login, kerjakan tes, kumpulkan kunci jawaban
  python main.py export         # Export soal ke JSON
  python main.py export --csv   # Export soal ke CSV
  python main.py stats          # Statistik keseluruhan
  python main.py list           # List semua sesi tes
"""

import sys
import os

from dotenv import load_dotenv
load_dotenv()

from rich.console import Console
from rich.table import Table
from rich import box

from storage.database import Database
from agent.selenium_agent import SeleniumAgent
from agent.http_agent import HTTPAgent
from agent.cookie_reader import get_cat_cookie
from export.exporter import Exporter

console = Console()


def print_help() -> None:
    console.print("""
[bold]BKN CAT Agent[/bold] - Otomasi Simulasi Ujian CPNS

[bold cyan]Perintah:[/bold cyan]
  [green]run[/green]                  Login otomatis + kerjakan 1 sesi simulasi
  [green]run --repeat 5[/green]       Jalankan 5 sesi berturut-turut
  [green]run --cookie-only[/green]    Pakai cookie dari Chrome/env (tanpa buka browser)
  [green]export[/green]               Export soal ke JSON (default)
  [green]export --csv[/green]         Export soal ke CSV
  [green]stats[/green]                Tampilkan statistik semua sesi
  [green]list[/green]                 List semua sesi tes

[bold cyan]Setup:[/bold cyan]
  1. Copy .env.example ke .env
  2. Isi ANTHROPIC_API_KEY, BKN_USERNAME, BKN_PASSWORD
  3. (Opsional) Isi BKN_SESSION_COOKIE jika pakai --cookie-only
""")


def cmd_run(repeat: int = 1, cookie_only: bool = False) -> None:
    db = Database()
    db.create_tables()

    if cookie_only:
        # Mode cookie-only: baca cookie dari Chrome / .env, jalankan HTTP agent langsung
        cookie = get_cat_cookie()
        if not cookie:
            cookie = os.getenv("BKN_SESSION_COOKIE", "").strip()
        if not cookie:
            console.print("[bold red]Session tidak ditemukan![/bold red]")
            console.print("[dim]Isi BKN_SESSION_COOKIE di .env atau login dulu di Chrome.[/dim]")
            db.close()
            return
        for i in range(1, repeat + 1):
            if repeat > 1:
                console.rule(f"[bold blue]Run #{i}/{repeat}[/bold blue]")
            agent = HTTPAgent(db=db, session_cookie=cookie)
            agent.run()
    else:
        # Mode penuh: Selenium auto-login → cookie → HTTP agent
        agent = SeleniumAgent(db=db)
        agent.run(repeat=repeat, delay_between=10)

    db.close()


def cmd_export(use_csv: bool = False) -> None:
    db = Database()
    db.create_tables()
    exporter = Exporter(db)

    if use_csv:
        path = exporter.export_csv()
    else:
        path = exporter.export_json()

    if path:
        console.print(f"\n[bold green]File disimpan:[/bold green] {path}")
    db.close()


def cmd_stats() -> None:
    db = Database()
    db.create_tables()
    stats = db.get_session_stats()

    console.print("\n[bold cyan]=== STATISTIK KESELURUHAN ===[/bold cyan]")
    console.print(f"Total soal terkumpul : [bold]{stats['total_questions']}[/bold]")
    console.print(f"Dijawab AI           : [bold]{stats['answered_by_ai']}[/bold]")
    console.print(f"AI benar             : [bold]{stats['correct_by_ai']}[/bold]")
    console.print(f"Akurasi AI           : [bold]{stats['accuracy_pct']}%[/bold]")

    if stats["by_category"]:
        table = Table(title="Per Kategori", box=box.ROUNDED)
        table.add_column("Kategori", style="cyan")
        table.add_column("Total", justify="right")
        table.add_column("Benar", justify="right", style="green")
        table.add_column("Akurasi", justify="right", style="yellow")

        for cat, data in stats["by_category"].items():
            table.add_row(
                cat,
                str(data["total"]),
                str(data["correct"]),
                f"{data['accuracy_pct']}%",
            )
        console.print(table)

    db.close()


def cmd_list() -> None:
    db = Database()
    db.create_tables()
    sessions = db.get_all_sessions()

    if not sessions:
        console.print("[yellow]Belum ada sesi tes.[/yellow]")
        db.close()
        return

    table = Table(title="Sesi Tes", box=box.ROUNDED)
    table.add_column("ID", justify="right", style="dim")
    table.add_column("Mulai", style="cyan")
    table.add_column("Soal", justify="right")
    table.add_column("Skor", justify="right", style="yellow")
    table.add_column("TWK", justify="right")
    table.add_column("TIU", justify="right")
    table.add_column("TKP", justify="right")

    for s in sessions:
        table.add_row(
            str(s["id"]),
            str(s["started_at"])[:19],
            str(s["total_questions"]),
            f"{s['score']}",
            f"{s.get('score_twk', 0.0)}",
            f"{s.get('score_tiu', 0.0)}",
            f"{s.get('score_tkp', 0.0)}",
        )
    console.print(table)
    db.close()


def _parse_repeat(args: list) -> int:
    """Ambil nilai --repeat N dari args, default 1."""
    try:
        idx = args.index("--repeat")
        return int(args[idx + 1])
    except (ValueError, IndexError):
        return 1


def main() -> None:
    args = sys.argv[1:]
    cmd = args[0] if args else "help"

    if cmd == "run":
        repeat = _parse_repeat(args)
        cookie_only = "--cookie-only" in args
        cmd_run(repeat=repeat, cookie_only=cookie_only)
    elif cmd == "export":
        use_csv = "--csv" in args
        cmd_export(use_csv)
    elif cmd == "stats":
        cmd_stats()
    elif cmd == "list":
        cmd_list()
    else:
        print_help()


if __name__ == "__main__":
    main()
