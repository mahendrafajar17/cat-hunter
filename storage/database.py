"""
SQLite database layer for the BKN CAT automation agent.

Schema:
  test_sessions  - one row per automation run
  questions      - one row per scraped question (FK → test_sessions)
"""

import sqlite3
import os
from datetime import datetime
from typing import Optional, List
from rich.console import Console

from .models import Question, TestSession

console = Console()

# Path to the SQLite database file, relative to the project root
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "cpns_questions.db")


class Database:
    """
    Thin wrapper around sqlite3 providing CRUD operations for
    TestSession and Question objects.

    Usage:
        db = Database()
        db.create_tables()
        session_id = db.save_session(session)
        db.save_question(question)
    """

    def __init__(self, db_path: str = DB_PATH) -> None:
        self.db_path = db_path
        # Ensure the parent directory exists
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.conn: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------

    def connect(self) -> None:
        """Open a connection to the SQLite database."""
        self.conn = sqlite3.connect(self.db_path)
        # Return rows as dict-like objects
        self.conn.row_factory = sqlite3.Row
        # Enable foreign key enforcement
        self.conn.execute("PRAGMA foreign_keys = ON")
        console.log(f"[green]Database connected:[/green] {self.db_path}")

    def close(self) -> None:
        """Commit any pending changes and close the connection."""
        if self.conn:
            self.conn.commit()
            self.conn.close()
            self.conn = None

    def _get_conn(self) -> sqlite3.Connection:
        """Return an open connection, creating one if necessary."""
        if not self.conn:
            self.connect()
        return self.conn  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Schema management
    # ------------------------------------------------------------------

    def create_tables(self) -> None:
        """Create the database schema if it doesn't already exist."""
        conn = self._get_conn()
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS test_sessions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at      TEXT    NOT NULL,
                finished_at     TEXT,
                total_questions INTEGER NOT NULL DEFAULT 0,
                correct_count   INTEGER NOT NULL DEFAULT 0,
                score           REAL    NOT NULL DEFAULT 0.0,
                raw_score       REAL    NOT NULL DEFAULT 0.0,
                score_twk       REAL    NOT NULL DEFAULT 0.0,
                score_tiu       REAL    NOT NULL DEFAULT 0.0,
                score_tkp       REAL    NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS questions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id      INTEGER NOT NULL REFERENCES test_sessions(id),
                number          INTEGER NOT NULL,
                text            TEXT    NOT NULL,
                option_a        TEXT    NOT NULL DEFAULT '',
                option_b        TEXT    NOT NULL DEFAULT '',
                option_c        TEXT    NOT NULL DEFAULT '',
                option_d        TEXT    NOT NULL DEFAULT '',
                option_e        TEXT    NOT NULL DEFAULT '',
                correct_answer  TEXT,
                ai_answer       TEXT,
                is_ai_correct   INTEGER,            -- stored as 0/1/NULL
                category        TEXT    NOT NULL DEFAULT 'UNKNOWN',
                scraped_at      TEXT    NOT NULL
            );

            -- Speed up common look-ups
            CREATE INDEX IF NOT EXISTS idx_questions_session ON questions(session_id);
            CREATE INDEX IF NOT EXISTS idx_questions_category ON questions(category);
            """
        )
        conn.commit()

        # Migrasi: tambah kolom baru jika belum ada
        existing = {r[1] for r in conn.execute("PRAGMA table_info(test_sessions)").fetchall()}
        for col, typedef in [
            ("score_twk", "REAL NOT NULL DEFAULT 0.0"),
            ("score_tiu", "REAL NOT NULL DEFAULT 0.0"),
            ("score_tkp", "REAL NOT NULL DEFAULT 0.0"),
        ]:
            if col not in existing:
                conn.execute(f"ALTER TABLE test_sessions ADD COLUMN {col} {typedef}")
        conn.commit()
        console.log("[green]Database tables ready.[/green]")

    # ------------------------------------------------------------------
    # TestSession operations
    # ------------------------------------------------------------------

    def save_session(self, session: TestSession) -> int:
        """
        Insert a new TestSession row (or update if session.id is set).
        Returns the row id.
        """
        conn = self._get_conn()
        if session.id is None:
            # INSERT
            cur = conn.execute(
                """
                INSERT INTO test_sessions
                    (started_at, finished_at, total_questions, correct_count,
                     score, raw_score, score_twk, score_tiu, score_tkp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _dt_str(session.started_at),
                    _dt_str(session.finished_at),
                    session.total_questions,
                    session.correct_count,
                    session.score,
                    session.raw_score,
                    session.score_twk,
                    session.score_tiu,
                    session.score_tkp,
                ),
            )
            conn.commit()
            session.id = cur.lastrowid
        else:
            # UPDATE
            conn.execute(
                """
                UPDATE test_sessions SET
                    finished_at     = ?,
                    total_questions = ?,
                    correct_count   = ?,
                    score           = ?,
                    raw_score       = ?,
                    score_twk       = ?,
                    score_tiu       = ?,
                    score_tkp       = ?
                WHERE id = ?
                """,
                (
                    _dt_str(session.finished_at),
                    session.total_questions,
                    session.correct_count,
                    session.score,
                    session.raw_score,
                    session.score_twk,
                    session.score_tiu,
                    session.score_tkp,
                    session.id,
                ),
            )
            conn.commit()
        return session.id  # type: ignore[return-value]

    def get_all_sessions(self) -> List[dict]:
        """Return all test sessions as a list of dicts."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM test_sessions ORDER BY started_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Question operations
    # ------------------------------------------------------------------

    def save_question(self, question: Question) -> int:
        """
        Insert a new Question row (or update if question.id is set).
        Returns the row id.
        """
        conn = self._get_conn()
        is_correct_int = None
        if question.is_ai_correct is not None:
            is_correct_int = 1 if question.is_ai_correct else 0

        if question.id is None:
            cur = conn.execute(
                """
                INSERT INTO questions
                    (session_id, number, text,
                     option_a, option_b, option_c, option_d, option_e,
                     correct_answer, ai_answer, is_ai_correct, category, scraped_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    question.session_id,
                    question.number,
                    question.text,
                    question.option_a,
                    question.option_b,
                    question.option_c,
                    question.option_d,
                    question.option_e,
                    question.correct_answer,
                    question.ai_answer,
                    is_correct_int,
                    question.category,
                    _dt_str(question.scraped_at),
                ),
            )
            conn.commit()
            question.id = cur.lastrowid
        else:
            conn.execute(
                """
                UPDATE questions SET
                    correct_answer = ?,
                    ai_answer      = ?,
                    is_ai_correct  = ?,
                    category       = ?
                WHERE id = ?
                """,
                (
                    question.correct_answer,
                    question.ai_answer,
                    is_correct_int,
                    question.category,
                    question.id,
                ),
            )
            conn.commit()
        return question.id  # type: ignore[return-value]

    def update_question_answers(
        self,
        question_id: int,
        correct_answer: Optional[str],
        ai_answer: Optional[str],
        is_ai_correct: Optional[bool],
    ) -> None:
        """Convenience method to patch answer fields without re-saving the full model."""
        is_correct_int = None
        if is_ai_correct is not None:
            is_correct_int = 1 if is_ai_correct else 0

        conn = self._get_conn()
        conn.execute(
            """
            UPDATE questions
            SET correct_answer = ?, ai_answer = ?, is_ai_correct = ?
            WHERE id = ?
            """,
            (correct_answer, ai_answer, is_correct_int, question_id),
        )
        conn.commit()

    def get_all_questions(self, session_id: Optional[int] = None) -> List[dict]:
        """
        Return all questions, optionally filtered by session_id.
        Rows are returned as a list of plain dicts.
        """
        conn = self._get_conn()
        if session_id is not None:
            rows = conn.execute(
                "SELECT * FROM questions WHERE session_id = ? ORDER BY number",
                (session_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM questions ORDER BY session_id, number"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_session_stats(self, session_id: Optional[int] = None) -> dict:
        """
        Return aggregate statistics for a session (or all sessions combined).

        Returns dict with keys:
          total_questions, answered_by_ai, correct_by_ai, accuracy_pct,
          by_category (dict category → {total, correct, accuracy_pct})
        """
        conn = self._get_conn()

        base_filter = "WHERE session_id = ?" if session_id is not None else ""
        params: tuple = (session_id,) if session_id is not None else ()

        row = conn.execute(
            f"""
            SELECT
                COUNT(*)                            AS total_questions,
                COUNT(ai_answer)                    AS answered_by_ai,
                SUM(CASE WHEN is_ai_correct = 1 THEN 1 ELSE 0 END) AS correct_by_ai
            FROM questions {base_filter}
            """,
            params,
        ).fetchone()

        total = row["total_questions"] or 0
        correct = row["correct_by_ai"] or 0
        answered = row["answered_by_ai"] or 0
        accuracy = round(correct / total * 100, 2) if total > 0 else 0.0

        # Per-category breakdown
        cat_rows = conn.execute(
            f"""
            SELECT
                category,
                COUNT(*)                            AS total,
                SUM(CASE WHEN is_ai_correct = 1 THEN 1 ELSE 0 END) AS correct
            FROM questions {base_filter}
            GROUP BY category
            """,
            params,
        ).fetchall()

        by_category = {}
        for cr in cat_rows:
            cat_total = cr["total"] or 0
            cat_correct = cr["correct"] or 0
            by_category[cr["category"]] = {
                "total": cat_total,
                "correct": cat_correct,
                "accuracy_pct": round(cat_correct / cat_total * 100, 2) if cat_total > 0 else 0.0,
            }

        return {
            "total_questions": total,
            "answered_by_ai": answered,
            "correct_by_ai": correct,
            "accuracy_pct": accuracy,
            "by_category": by_category,
        }


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------


def _dt_str(dt: Optional[datetime]) -> Optional[str]:
    """Convert a datetime to an ISO-8601 string, or return None."""
    return dt.isoformat() if dt else None
