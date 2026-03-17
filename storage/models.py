"""
Data models for BKN CAT automation agent.
Uses Python dataclasses for clean, typed data structures.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Question:
    """
    Represents a single question scraped from the CAT exam portal.

    Fields:
        id              - Auto-assigned primary key in SQLite
        session_id      - FK to TestSession
        number          - Question number within the test (1-indexed)
        text            - Full question text
        option_a/b/c/d/e - Answer option text for each letter
        correct_answer  - The correct answer letter (A/B/C/D/E), filled after test submission
        ai_answer       - Answer chosen by Claude AI (A/B/C/D/E)
        is_ai_correct   - True if ai_answer == correct_answer
        category        - Detected exam category: TWK, TIU, TKP, or UNKNOWN
        scraped_at      - Timestamp when this question was scraped
    """

    session_id: int
    number: int
    text: str
    option_a: str = ""
    option_b: str = ""
    option_c: str = ""
    option_d: str = ""
    option_e: str = ""
    correct_answer: Optional[str] = None
    ai_answer: Optional[str] = None
    is_ai_correct: Optional[bool] = None
    category: str = "UNKNOWN"
    scraped_at: datetime = field(default_factory=datetime.now)
    id: Optional[int] = None

    def options_as_dict(self) -> dict:
        """Return options as a dict keyed by letter, filtering out empty options."""
        raw = {
            "A": self.option_a,
            "B": self.option_b,
            "C": self.option_c,
            "D": self.option_d,
            "E": self.option_e,
        }
        return {k: v for k, v in raw.items() if v.strip()}

    def mark_ai_result(self, correct_answer: str) -> None:
        """
        Set correct_answer and compute is_ai_correct.
        Normalises both values to uppercase before comparison.
        """
        self.correct_answer = correct_answer.strip().upper() if correct_answer else None
        if self.ai_answer and self.correct_answer:
            self.is_ai_correct = self.ai_answer.upper() == self.correct_answer


@dataclass
class TestSession:
    """
    Represents one complete test session (from start to submission + result collection).

    Fields:
        id              - Auto-assigned primary key in SQLite
        started_at      - When the session was started
        finished_at     - When results were fully collected (may be None if agent crashed)
        total_questions - Total number of questions in the test
        correct_count   - Number of questions answered correctly by AI
        score           - Final score as shown by the portal (0–100 scale, portal may vary)
        raw_score       - Raw score value returned by portal (e.g. total points)
    """

    started_at: datetime = field(default_factory=datetime.now)
    finished_at: Optional[datetime] = None
    total_questions: int = 0
    correct_count: int = 0
    score: float = 0.0
    raw_score: float = 0.0
    score_twk: float = 0.0
    score_tiu: float = 0.0
    score_tkp: float = 0.0
    id: Optional[int] = None

    def compute_accuracy(self) -> float:
        """Return AI accuracy as a percentage (0–100). Returns 0 if no questions."""
        if self.total_questions == 0:
            return 0.0
        return round(self.correct_count / self.total_questions * 100, 2)

    def finalize(self, questions: list["Question"]) -> None:
        """
        Compute correct_count from a list of Question objects and set finished_at.
        Call this after all correct answers have been resolved.
        """
        self.finished_at = datetime.now()
        self.total_questions = len(questions)
        self.correct_count = sum(1 for q in questions if q.is_ai_correct is True)
