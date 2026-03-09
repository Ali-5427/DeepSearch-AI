import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional


class InteractionCollector:
    """SQLite logger for research interactions and feedback."""

    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            base_dir = Path(__file__).parent.parent
            db_path = str(base_dir / "memory" / "interactions.db")

        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        """Get a new connection (thread-safe: one connection per call)."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Initialize the database schema."""
        conn = self._get_conn()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS interactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT UNIQUE NOT NULL,
                    query TEXT NOT NULL,
                    niche TEXT DEFAULT 'General',
                    agent_state_json TEXT,
                    report TEXT,
                    confidence REAL DEFAULT 0.0,
                    verified_sources_count INTEGER DEFAULT 0,
                    loop_count INTEGER DEFAULT 0,
                    user_rating REAL DEFAULT NULL,
                    time_on_report REAL DEFAULT NULL,
                    did_copy INTEGER DEFAULT 0,
                    did_export INTEGER DEFAULT 0,
                    quality_score REAL DEFAULT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS training_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    interactions_count INTEGER DEFAULT 0,
                    model_path TEXT,
                    notes TEXT,
                    created_at TEXT NOT NULL
                )
            """)

            conn.commit()
        finally:
            conn.close()

    def log_interaction(
        self,
        session_id: str,
        query: str,
        agent_state: Dict[str, Any],
        report: str
    ):
        """Log or update a research interaction."""
        now = datetime.utcnow().isoformat()
        niche = agent_state.get("niche", "General")
        confidence = agent_state.get("confidence", 0.0)
        verified_count = len(agent_state.get("verified_sources", []))
        loop_count = agent_state.get("loop_count", 0)

        # Serialize state (excluding large content)
        state_to_store = {
            k: v for k, v in agent_state.items()
            if k not in ("scraped_content",)
        }
        # Truncate logs to avoid huge storage
        if "logs" in state_to_store:
            state_to_store["logs"] = state_to_store["logs"][-50:]

        state_json = json.dumps(state_to_store, default=str)

        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO interactions
                    (session_id, query, niche, agent_state_json, report, confidence,
                     verified_sources_count, loop_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    agent_state_json = excluded.agent_state_json,
                    report = excluded.report,
                    confidence = excluded.confidence,
                    verified_sources_count = excluded.verified_sources_count,
                    loop_count = excluded.loop_count,
                    updated_at = excluded.updated_at
            """, (session_id, query, niche, state_json, report, confidence,
                  verified_count, loop_count, now, now))
            conn.commit()
        finally:
            conn.close()

    def update_feedback(
        self,
        session_id: str,
        rating: float,
        time_on_report: float,
        did_copy: bool,
        did_export: bool
    ):
        """Update user feedback for a session."""
        now = datetime.utcnow().isoformat()
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE interactions SET
                    user_rating = ?,
                    time_on_report = ?,
                    did_copy = ?,
                    did_export = ?,
                    updated_at = ?
                WHERE session_id = ?
            """, (rating, time_on_report, int(did_copy), int(did_export), now, session_id))
            conn.commit()
        finally:
            conn.close()

    def get_interactions_count_since(self, since_date: str) -> int:
        """Get count of interactions since a given date."""
        conn = self._get_conn()
        try:
            cursor = conn.execute(
                "SELECT COUNT(*) FROM interactions WHERE created_at >= ?",
                (since_date,)
            )
            return cursor.fetchone()[0]
        finally:
            conn.close()

    def get_quality_interactions(self, min_quality: float = 0.7, limit: int = 1000) -> list:
        """Get interactions above a quality threshold."""
        conn = self._get_conn()
        try:
            cursor = conn.execute("""
                SELECT * FROM interactions
                WHERE quality_score >= ?
                ORDER BY created_at DESC
                LIMIT ?
            """, (min_quality, limit))
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def log_training_event(self, event_type: str, interactions_count: int,
                           model_path: str = "", notes: str = ""):
        """Log a training event."""
        now = datetime.utcnow().isoformat()
        conn = self._get_conn()
        try:
            conn.execute("""
                INSERT INTO training_events
                    (event_type, interactions_count, model_path, notes, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (event_type, interactions_count, model_path, notes, now))
            conn.commit()
        finally:
            conn.close()
