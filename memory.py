"""
Local Memory Engine for Wingman
Stores past notes, meeting agreements, deadlines, and project context.
Supports microsecond lookups with temporal and keyword filtering.
"""

import sqlite3
import datetime
from typing import List, Dict, Any, Optional

DB_PATH = "wingman_memory.db"

class MemoryEngine:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Create notes table with metadata
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TIMESTAMP,
                category TEXT,
                topic TEXT,
                summary TEXT,
                full_text TEXT,
                keywords TEXT
            )
        """)

        # Full-text search virtual table for instant retrieval
        cursor.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                topic,
                summary,
                full_text,
                keywords,
                content='notes',
                content_rowid='id'
            )
        """)
        conn.commit()
        conn.close()

    def add_note(self, topic: str, summary: str, full_text: str, keywords: List[str], days_ago: int = 0, category: str = "general"):
        created_at = (datetime.datetime.now() - datetime.timedelta(days=days_ago)).isoformat()
        keywords_str = " ".join([k.lower() for k in keywords])

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO notes (created_at, category, topic, summary, full_text, keywords)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (created_at, category, topic, summary, full_text, keywords_str))
        
        note_id = cursor.lastrowid
        cursor.execute("""
            INSERT INTO notes_fts (rowid, topic, summary, full_text, keywords)
            VALUES (?, ?, ?, ?, ?)
        """, (note_id, topic, summary, full_text, keywords_str))
        
        conn.commit()
        conn.close()
        return note_id

    def speculative_query(self, keywords: List[str], temporal_days_max: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Fast sub-10ms lookup matching extracted stream tokens against memory notes.
        """
        if not keywords:
            return []

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Build clean FTS search query e.g. "pricing OR server OR budget"
        query_terms = " OR ".join([f'"{k}"' for k in keywords if len(k) > 2])
        if not query_terms:
            return []

        try:
            sql = """
                SELECT n.id, n.created_at, n.topic, n.summary, n.full_text
                FROM notes_fts fts
                JOIN notes n ON n.id = fts.rowid
                WHERE notes_fts MATCH ?
            """
            params = [query_terms]

            if temporal_days_max is not None:
                cutoff = (datetime.datetime.now() - datetime.timedelta(days=temporal_days_max)).isoformat()
                sql += " AND n.created_at >= ?"
                params.append(cutoff)

            sql += " ORDER BY rank LIMIT 3"
            cursor.execute(sql, params)
            rows = cursor.fetchall()

            results = []
            for r in rows:
                results.append({
                    "id": r["id"],
                    "created_at": r["created_at"],
                    "topic": r["topic"],
                    "summary": r["summary"],
                    "full_text": r["full_text"]
                })
            conn.close()
            return results
        except Exception as e:
            conn.close()
            return []

    def count_notes(self) -> int:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM notes")
        count = cursor.fetchone()[0]
        conn.close()
        return count

    def list_notes(self) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT id, created_at, category, topic, summary FROM notes ORDER BY created_at DESC")
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows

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
