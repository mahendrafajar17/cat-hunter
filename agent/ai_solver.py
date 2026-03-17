import os
import re
import random
from typing import Optional
from anthropic import Anthropic
from rich.console import Console

console = Console()

SYSTEM_PROMPT = """Kamu adalah expert pengerjaan soal ujian CPNS (Calon Pegawai Negeri Sipil) Indonesia.
Kamu ahli dalam tiga kategori soal:
- TWK (Tes Wawasan Kebangsaan): Pancasila, UUD 1945, NKRI, Bhinneka Tunggal Ika
- TIU (Tes Intelegensi Umum): Logika, matematika, analogi verbal, silogisme
- TKP (Tes Karakteristik Pribadi): Sikap kerja, pelayanan publik, profesionalisme

Instruksi:
1. Baca soal dan semua pilihan jawaban dengan teliti
2. Tentukan kategori soal (TWK/TIU/TKP)
3. Analisis dan pilih jawaban yang paling tepat
4. Jawab HANYA dengan satu huruf kapital: A, B, C, D, atau E
5. Jangan tambahkan penjelasan apapun, HANYA huruf jawabannya saja

Contoh output yang benar: A
Contoh output yang salah: "Jawaban adalah A karena..."
"""


class AISolver:
    """Uses Claude API to answer CPNS exam questions."""

    def __init__(self) -> None:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        base_url = os.getenv("ANTHROPIC_BASE_URL")
        if not api_key:
            console.log("[yellow]ANTHROPIC_API_KEY tidak ditemukan, akan pakai jawaban random sebagai fallback.[/yellow]")
            self.client = None
        else:
            kwargs = {"api_key": api_key}
            if base_url:
                kwargs["base_url"] = base_url
                console.log(f"[dim]AI base URL: {base_url}[/dim]")
            self.client = Anthropic(**kwargs)

    def solve_question(self, question_text: str, options: dict) -> str:
        """
        Ask Claude to answer a multiple-choice question.

        Args:
            question_text: The question text
            options: Dict like {"A": "...", "B": "...", ...}

        Returns:
            Answer letter (A/B/C/D/E)
        """
        if self.client is None:
            return self._random_answer(options)

        options_text = "\n".join(f"{k}. {v}" for k, v in options.items())
        user_message = f"Soal:\n{question_text}\n\nPilihan Jawaban:\n{options_text}"

        try:
            response = self.client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=10,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_message}],
            )
            raw = response.content[0].text.strip()
            answer = self._extract_letter(raw, options)
            console.log(f"[cyan]AI jawab:[/cyan] {answer}")
            return answer
        except Exception as e:
            console.log(f"[red]AI error:[/red] {e}. Pakai random.")
            return self._random_answer(options)

    def _extract_letter(self, raw: str, options: dict) -> str:
        """Extract a valid answer letter from Claude's response."""
        match = re.search(r"\b([A-E])\b", raw.upper())
        if match and match.group(1) in options:
            return match.group(1)
        # Fallback: return first char if it's a valid option
        first = raw.upper()[:1]
        if first in options:
            return first
        return self._random_answer(options)

    def _random_answer(self, options: dict) -> str:
        """Return a random valid answer letter."""
        choice = random.choice(list(options.keys()))
        console.log(f"[dim]Random fallback jawab:[/dim] {choice}")
        return choice

    def detect_category(self, question_text: str) -> str:
        """
        Heuristic to detect question category from text.
        Returns: TWK, TIU, TKP, or UNKNOWN
        """
        text_lower = question_text.lower()

        twk_keywords = ["pancasila", "uud", "undang-undang", "bhineka", "nkri", "negara",
                        "wawasan kebangsaan", "konstitusi", "amandemen", "pembukaan uud"]
        tiu_keywords = ["berapa", "hitunglah", "jika", "sama dengan", "nilai x", "silogisme",
                        "analogi", "deret", "lanjutan", "logika", "hitung", "persentase"]
        tkp_keywords = ["anda sebagai", "sikap anda", "yang sebaiknya", "pelayanan",
                        "rekan kerja", "atasan", "pegawai", "instansi", "tugas anda"]

        for kw in twk_keywords:
            if kw in text_lower:
                return "TWK"
        for kw in tiu_keywords:
            if kw in text_lower:
                return "TIU"
        for kw in tkp_keywords:
            if kw in text_lower:
                return "TKP"
        return "UNKNOWN"
