import json
import csv
import os
from datetime import datetime
from typing import List
from pathlib import Path
from rich.console import Console

from storage.database import Database

console = Console()

EXPORT_DIR = Path(__file__).parent.parent / "data"


class Exporter:
    def __init__(self, db: Database) -> None:
        self.db = db
        EXPORT_DIR.mkdir(exist_ok=True)

    def export_json(self, session_id: int = None, filename: str = None) -> str:
        questions = self.db.get_all_questions(session_id)
        sessions = self.db.get_all_sessions()

        data = {
            "exported_at": datetime.now().isoformat(),
            "sessions": sessions,
            "questions": questions,
        }

        if not filename:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"cpns_questions_{ts}.json"

        path = EXPORT_DIR / filename
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)

        console.log(f"[green]Export JSON:[/green] {path}")
        return str(path)

    def export_csv(self, session_id: int = None, filename: str = None) -> str:
        questions = self.db.get_all_questions(session_id)

        if not filename:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"cpns_questions_{ts}.csv"

        path = EXPORT_DIR / filename
        if not questions:
            console.log("[yellow]Tidak ada soal untuk diekspor.[/yellow]")
            return ""

        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=questions[0].keys())
            writer.writeheader()
            writer.writerows(questions)

        console.log(f"[green]Export CSV:[/green] {path}")
        return str(path)
