"""
Local memory vault for meeting notes, decisions, deadlines, and project context.
"""

import datetime
import sqlite3
from contextlib import closing
from typing import Any, Dict, List, Optional

DB_PATH = "wingman_memory.db"


class MemoryEngine:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TIMESTAMP,
                    category TEXT,
                    topic TEXT,
                    summary TEXT,
                    full_text TEXT,
                    keywords TEXT,
                    source TEXT
                )
            """)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
            if "source" not in columns:
                conn.execute("ALTER TABLE notes ADD COLUMN source TEXT")

            has_index = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'notes_fts'"
            ).fetchone()
            if not has_index:
                conn.execute("""
                    CREATE VIRTUAL TABLE notes_fts USING fts5(
                        topic,
                        summary,
                        full_text,
                        keywords,
                        content='notes',
                        content_rowid='id'
                    )
                """)
                conn.execute("INSERT INTO notes_fts(notes_fts) VALUES ('rebuild')")

    def add_note(
        self,
        topic: str,
        summary: str,
        full_text: str,
        keywords: List[str],
        days_ago: int = 0,
        category: str = "general",
        source: Optional[str] = None,
        recorded_on: Optional[datetime.date] = None,
        undated: bool = False,
    ) -> int:
        created_at = None if undated else (
            recorded_on or datetime.datetime.now() - datetime.timedelta(days=days_ago)
        ).isoformat()
        keywords_str = " ".join(k.lower() for k in keywords)
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            note_id = conn.execute("""
                INSERT INTO notes (created_at, category, topic, summary, full_text, keywords, source)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (created_at, category, topic, summary, full_text, keywords_str, source)).lastrowid
            conn.execute("""
                INSERT INTO notes_fts (rowid, topic, summary, full_text, keywords)
                VALUES (?, ?, ?, ?, ?)
            """, (note_id, topic, summary, full_text, keywords_str))
        return note_id

    def delete_note(self, note_id: int) -> bool:
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("""
                SELECT id, topic, summary, full_text, keywords FROM notes WHERE id = ?
            """, (note_id,)).fetchone()
            if row is None:
                return False
            # External-content FTS5 indexes need the original indexed values.
            conn.execute("""
                INSERT INTO notes_fts (notes_fts, rowid, topic, summary, full_text, keywords)
                VALUES ('delete', ?, ?, ?, ?, ?)
            """, row)
            conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return True

    def speculative_query(
        self, keywords: List[str], temporal_days_max: Optional[int] = None, *,
        date_range: Optional[tuple[datetime.date, datetime.date]] = None,
    ) -> List[Dict[str, Any]]:
        """Look up notes containing one or more of the search terms."""
        query_terms = " OR ".join(
            '"' + term.replace('"', '""') + '"' for term in keywords if len(term.strip()) > 1
        )
        if not query_terms:
            return []

        sql = """
            SELECT n.id, n.created_at, n.topic, n.summary, n.full_text, n.keywords, n.source
            FROM notes_fts fts
            JOIN notes n ON n.id = fts.rowid
            WHERE notes_fts MATCH ?
        """
        params = [query_terms]
        if temporal_days_max is not None:
            cutoff = (datetime.datetime.now() - datetime.timedelta(days=temporal_days_max)).isoformat()
            sql += " AND n.created_at >= ?"
            params.append(cutoff)
        if date_range is not None:
            sql += " AND n.created_at >= ? AND n.created_at < ?"
            params.extend(day.isoformat() for day in date_range)
        sql += " ORDER BY bm25(notes_fts, 4, 2, 1, 3), n.created_at DESC, n.id DESC LIMIT 3"

        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(sql, params)]

    def count_notes(self) -> int:
        with closing(sqlite3.connect(self.db_path)) as conn:
            return conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]

    def list_notes(self) -> List[Dict[str, Any]]:
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute("""
                SELECT id, created_at, category, topic, summary, source
                FROM notes ORDER BY created_at DESC, id DESC
            """)]


def seed_sample_data(engine: MemoryEngine):
    """Seed sample notes only if the vault is currently empty."""
    if engine.count_notes() > 0:
        return
    # 1. Project pricing from 7 days ago ("last week")
    engine.add_note(
        topic="Cloud Server Pricing Agreement",
        summary="Agreed on ₹45,000/mo cloud budget with 10% discount for 6 months.",
        full_text="Meeting with Rohan from AWS/Hostinger: We finalized ₹45,000/month cloud budget for the cluster, capped at 10% discount.",
        keywords=["pricing", "server", "cloud", "budget", "cost", "aws", "rohan", "45k", "discount"],
        days_ago=7,
        category="finance"
    )

    # 2. Assignment / Viva deadline
    engine.add_note(
        topic="Compiler Design Lab Viva Deadline",
        summary="Lab submission by 15th Nov, viva starts at 2:30 PM.",
        full_text="Professor Sharma announced compiler design project submission deadline is Friday 15th, viva starts at 2:30 PM sharp.",
        keywords=["deadline", "submission", "viva", "sharma", "compiler", "lab", "date"],
        days_ago=3,
        category="academic"
    )

    # 3. Technical architecture decision
    engine.add_note(
        topic="Database choice for Mobile App",
        summary="Decided on SQLite + LanceDB over PostgreSQL for local offline-first speed.",
        full_text="We decided to use SQLite with local embeddings instead of a heavy PostgreSQL backend to keep latency below 100ms.",
        keywords=["database", "architecture", "sqlite", "lancedb", "postgres", "backend", "latency"],
        days_ago=12,
        category="technical"
    )

if __name__ == "__main__":
    eng = MemoryEngine()
    seed_sample_data(eng)
    print("Memory database initialized and seeded with 3 realistic past notes.")
