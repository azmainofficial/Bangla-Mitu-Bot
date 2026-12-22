"""
Privacy-safe local SQLite storage for Mitu Bot v2 (data/mitu_stats.db).

Stores ONLY anonymous exhibition counters, question accuracy aggregates,
and daily leaderboard scores. Zero camera frames or voice recordings are ever stored.
"""

from __future__ import annotations

import datetime
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = ROOT / "data" / "mitu_stats.db"


class MituStorage:
    """Thread-safe SQLite persistence for sessions, question stats, and daily leaderboard."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    day TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    score INTEGER NOT NULL DEFAULT 0,
                    p2_score INTEGER NOT NULL DEFAULT 0,
                    questions_answered INTEGER NOT NULL DEFAULT 0,
                    duration_sec REAL NOT NULL DEFAULT 0.0,
                    exit_reason TEXT NOT NULL DEFAULT '',
                    completed INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS question_stats (
                    question_id TEXT PRIMARY KEY,
                    times_asked INTEGER NOT NULL DEFAULT 0,
                    times_correct INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS leaderboard (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    day TEXT NOT NULL,
                    player_label TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'solo'
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(day);
                CREATE INDEX IF NOT EXISTS idx_lb_day_score ON leaderboard(day, score DESC);
                CREATE TABLE IF NOT EXISTS unknown_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    question TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    learned_entry_id TEXT,
                    error_msg TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_unknown_status ON unknown_queue(status);
                """
            )

    @staticmethod
    def _today(now: Optional[datetime.datetime] = None) -> Tuple[str, str]:
        dt = now or datetime.datetime.now()
        return dt.isoformat(timespec="seconds"), dt.strftime("%Y-%m-%d")

    def record_session(
        self,
        mode: str,
        score: int,
        questions_answered: int,
        duration_sec: float,
        exit_reason: str,
        completed: bool,
        p2_score: int = 0,
        now: Optional[datetime.datetime] = None,
    ) -> int:
        ts, day = self._today(now)
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO sessions (ts, day, mode, score, p2_score, questions_answered, duration_sec, exit_reason, completed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, day, mode, int(score), int(p2_score), int(questions_answered), float(duration_sec), str(exit_reason), int(bool(completed))),
            )
            return int(cur.lastrowid)

    def record_question_result(self, question_id: str, is_correct: bool) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO question_stats (question_id, times_asked, times_correct)
                VALUES (?, 1, ?)
                ON CONFLICT(question_id) DO UPDATE SET
                    times_asked = times_asked + 1,
                    times_correct = times_correct + excluded.times_correct
                """,
                (str(question_id), int(bool(is_correct))),
            )

    def add_leaderboard_entry(
        self,
        player_label: str,
        score: int,
        mode: str = "solo",
        now: Optional[datetime.datetime] = None,
    ) -> None:
        if score <= 0:
            return
        ts, day = self._today(now)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO leaderboard (ts, day, player_label, score, mode) VALUES (?, ?, ?, ?, ?)",
                (ts, day, str(player_label), int(score), str(mode)),
            )

    def get_today_leaderboard(self, limit: int = 5, now: Optional[datetime.datetime] = None) -> List[Tuple[str, int]]:
        _, day = self._today(now)
        with self._lock:
            rows = self._conn.execute(
                "SELECT player_label, score FROM leaderboard WHERE day = ? ORDER BY score DESC, id ASC LIMIT ?",
                (day, int(limit)),
            ).fetchall()
        return [(str(r[0]), int(r[1])) for r in rows]

    def clear_today_leaderboard(self, now: Optional[datetime.datetime] = None) -> None:
        _, day = self._today(now)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM leaderboard WHERE day = ?", (day,))

    def get_today_summary(self, now: Optional[datetime.datetime] = None) -> Dict[str, Any]:
        _, day = self._today(now)
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(completed), 0), COALESCE(AVG(score), 0.0) FROM sessions WHERE day = ?",
                (day,),
            ).fetchone()
            visitors = int(row[0] or 0)
            completed = int(row[1] or 0)
            avg_score = round(float(row[2] or 0.0), 2)

            qrows = self._conn.execute(
                "SELECT question_id, times_asked, times_correct FROM question_stats WHERE times_asked > 0"
            ).fetchall()

        hardest = None
        easiest = None
        if qrows:
            scored = [(qid, corr / asked, asked) for qid, asked, corr in qrows]
            hardest = min(scored, key=lambda x: (x[1], -x[2]))[0]
            easiest = max(scored, key=lambda x: (x[1], x[2]))[0]

        return {
            "visitors_today": visitors,
            "completed_today": completed,
            "avg_score": avg_score,
            "hardest_question": hardest,
            "easiest_question": easiest,
            "leaderboard": self.get_today_leaderboard(limit=5, now=now),
        }

    def enqueue_unknown(self, question: str, now: Optional[datetime.datetime] = None) -> Optional[int]:
        """Queue an unknown multi-word question for later online Gemini learning (deduplicated)."""
        q = " ".join((question or "").split()).strip()
        if len(q) < 6 or len(q.split()) < 2:
            return None
        ts, _ = self._today(now)
        with self._lock, self._conn:
            exists = self._conn.execute(
                "SELECT id FROM unknown_queue WHERE question = ? AND status IN ('pending', 'learned') LIMIT 1",
                (q,),
            ).fetchone()
            if exists:
                return None
            cur = self._conn.execute(
                "INSERT INTO unknown_queue (ts, question, status) VALUES (?, ?, 'pending')",
                (ts, q),
            )
            return int(cur.lastrowid)

    def get_pending_unknowns(self, limit: int = 5) -> List[Tuple[int, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, question FROM unknown_queue WHERE status = 'pending' ORDER BY id ASC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [(int(r[0]), str(r[1])) for r in rows]

    def mark_unknown_learned(self, row_id: int, entry_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE unknown_queue SET status = 'learned', learned_entry_id = ?, error_msg = NULL WHERE id = ?",
                (str(entry_id), int(row_id)),
            )

    def mark_unknown_failed(self, row_id: int, error_msg: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE unknown_queue SET error_msg = ? WHERE id = ?",
                (str(error_msg)[:200], int(row_id)),
            )

    def get_queue_stats(self) -> Dict[str, Any]:
        with self._lock:
            p_cnt = int(self._conn.execute("SELECT COUNT(*) FROM unknown_queue WHERE status = 'pending'").fetchone()[0])
            l_cnt = int(self._conn.execute("SELECT COUNT(*) FROM unknown_queue WHERE status = 'learned'").fetchone()[0])
            recent = self._conn.execute(
                "SELECT question, status, learned_entry_id FROM unknown_queue ORDER BY id DESC LIMIT 6"
            ).fetchall()
        return {
            "pending": p_cnt,
            "learned": l_cnt,
            "recent": [{"question": r[0], "status": r[1], "entry_id": r[2]} for r in recent],
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
