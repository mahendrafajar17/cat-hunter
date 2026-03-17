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

import asyncio
import sys
import os
from pathlib import Path

# Load .env before anything else
from dotenv import load_dotenv
load_dotenv()

from rich.console import Console
from rich.table import Table
from rich import box

from storage.database import Database
from agent.browser import BrowserManager
from agent.cat_agent import CATAgent
from export.exporter import Exporter

console = Console()


def print_help() -> None:
    console.print("""
[bold]BKN CAT Agent[/bold] - Otomasi Simulasi Ujian CPNS

[bold cyan]Perintah:[/bold cyan]
  [green]run[/green]              Login dan kerjakan simulasi tes secara otomatis
  [green]export[/green]           Export soal ke JSON (default)
  [green]export --csv[/green]     Export soal ke CSV
  [green]stats[/green]            Tampilkan statistik semua sesi
  [green]list[/green]             List semua sesi tes
  [green]help[/green]             Tampilkan bantuan ini

[bold cyan]Setup:[/bold cyan]
  1. Copy .env.example ke .env
  2. Isi BKN_USERNAME, BKN_PASSWORD, ANTHROPIC_API_KEY
  3. Jalankan: pip install -r requirements.txt
  4. Jalankan: playwright install chromium
  5. Jalankan: python main.py run
""")


async def cmd_run() -> None:
    db = Database()
    db.create_tables()

    async with BrowserManager() as browser:
        agent = CATAgent(browser=browser, db=db)
        await agent.run()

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
    table.add_column("Selesai")
    table.add_column("Total Soal", justify="right")
    table.add_column("AI Benar", justify="right", style="green")
    table.add_column("Skor", justify="right", style="yellow")

    for s in sessions:
        table.add_row(
            str(s["id"]),
            str(s["started_at"])[:19],
            str(s["finished_at"] or "-")[:19],
            str(s["total_questions"]),
            str(s["correct_count"]),
            f"{s['score']}",
        )
    console.print(table)
    db.close()


def main() -> None:
    args = sys.argv[1:]
    cmd = args[0] if args else "help"

    if cmd == "run":
        asyncio.run(cmd_run())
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
