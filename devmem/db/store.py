"""
Database store for DevMem.

Handles SQLite connection, schema initialization, and queries.
Supports sqlite-vec extension for vector similarity search.
"""

from __future__ import annotations

import sqlite3
import struct
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Generator, Any

from devmem.config import get_config


class SessionStatus(str, Enum):
    """Status of a raw session."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class InsightType(str, Enum):
    """Type of extracted insight."""

    PREFERENCE = "PREFERENCE"
    DECISION = "DECISION"
    FIX = "FIX"
    ERROR_FIX = "ERROR_FIX"


@dataclass
class RawSession:
    """A raw terminal session log."""

    id: int
    timestamp: datetime
    command: str
    cwd: str
    full_text: bytes | None
    status: SessionStatus
    error_message: str | None
    created_at: datetime
    updated_at: datetime


@dataclass
class Insight:
    """An extracted insight from a session."""

    id: int
    session_id: int | None
    type: InsightType
    content: str
    created_at: datetime
    embedding: list[float] | None = None


def _serialize_vector(vec: list[float]) -> bytes:
    """Serialize a float vector to bytes for sqlite-vec."""
    return struct.pack(f"{len(vec)}f", *vec)


def _deserialize_vector(data: bytes) -> list[float]:
    """Deserialize bytes to a float vector."""
    n = len(data) // 4  # 4 bytes per float32
    return list(struct.unpack(f"{n}f", data))


class Database:
    """SQLite database wrapper with sqlite-vec support."""

    def __init__(self, db_path: Path | None = None) -> None:
        """Initialize database connection."""
        self.db_path = db_path or get_config().database.path
        self._conn: sqlite3.Connection | None = None
        self._vec_available: bool | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        """Get or create database connection."""
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                str(self.db_path),
                check_same_thread=False,
            )
            self._conn.row_factory = sqlite3.Row
            # Enable foreign keys
            self._conn.execute("PRAGMA foreign_keys = ON")
        return self._conn

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Cursor, None, None]:
        """Context manager for database transactions."""
        cursor = self.conn.cursor()
        try:
            yield cursor
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cursor.close()

    def close(self) -> None:
        """Close the database connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def initialize(self) -> None:
        """Initialize the database schema."""
        schema_path = Path(__file__).parent / "schema.sql"
        schema_sql = schema_path.read_text()

        with self.transaction() as cursor:
            cursor.executescript(schema_sql)

        # Try to load sqlite-vec extension and create vector table
        self._init_vector_table()

    def _init_vector_table(self) -> None:
        """Initialize the vector table if sqlite-vec is available."""
        if not self.has_vec_support():
            return

        # Create virtual table for vector search
        # Using 384 dimensions for BAAI/bge-small-en-v1.5
        with self.transaction() as cursor:
            cursor.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS vec_items USING vec0(
                    insight_id INTEGER PRIMARY KEY,
                    embedding FLOAT[384]
                )
            """)

    def has_vec_support(self) -> bool:
        """Check if sqlite-vec extension is available."""
        if self._vec_available is not None:
            return self._vec_available

        try:
            import sqlite_vec

            self.conn.enable_load_extension(True)
            sqlite_vec.load(self.conn)
            self.conn.enable_load_extension(False)
            self._vec_available = True
        except (ImportError, Exception):
            self._vec_available = False

        return self._vec_available

    # =========================================================================
    # Raw Sessions CRUD
    # =========================================================================

    def create_session(
        self,
        command: str,
        cwd: str,
        full_text: bytes | None = None,
        status: SessionStatus = SessionStatus.PENDING,
    ) -> int:
        """Create a new raw session and return its ID."""
        with self.transaction() as cursor:
            cursor.execute(
                """
                INSERT INTO raw_sessions (command, cwd, full_text, status)
                VALUES (?, ?, ?, ?)
                """,
                (command, cwd, full_text, status.value),
            )
            return cursor.lastrowid or 0

    def get_session(self, session_id: int) -> RawSession | None:
        """Get a session by ID."""
        cursor = self.conn.execute(
            "SELECT * FROM raw_sessions WHERE id = ?",
            (session_id,),
        )
        row = cursor.fetchone()
        return self._row_to_session(row) if row else None

    def get_pending_sessions(self) -> list[RawSession]:
        """Get all pending sessions."""
        cursor = self.conn.execute(
            "SELECT * FROM raw_sessions WHERE status = ? ORDER BY timestamp ASC",
            (SessionStatus.PENDING.value,),
        )
        return [self._row_to_session(row) for row in cursor.fetchall()]

    def update_session_status(
        self,
        session_id: int,
        status: SessionStatus,
        error_message: str | None = None,
    ) -> None:
        """Update a session's status."""
        with self.transaction() as cursor:
            if error_message:
                cursor.execute(
                    """
                    UPDATE raw_sessions 
                    SET status = ?, error_message = ?
                    WHERE id = ?
                    """,
                    (status.value, error_message, session_id),
                )
            else:
                cursor.execute(
                    "UPDATE raw_sessions SET status = ? WHERE id = ?",
                    (status.value, session_id),
                )

    def clear_session_content(self, session_id: int) -> None:
        """Clear the full_text blob to save space (retention policy)."""
        with self.transaction() as cursor:
            cursor.execute(
                "UPDATE raw_sessions SET full_text = NULL WHERE id = ?",
                (session_id,),
            )

    def get_session_stats(self) -> dict[str, Any]:
        """Get database statistics."""
        cursor = self.conn.execute("""
            SELECT 
                COUNT(*) as total_sessions,
                SUM(CASE WHEN status = 'PENDING' THEN 1 ELSE 0 END) as pending,
                SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) as completed,
                SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed
            FROM raw_sessions
        """)
        row = cursor.fetchone()

        insights_cursor = self.conn.execute("SELECT COUNT(*) FROM insights")
        insights_count = insights_cursor.fetchone()[0]

        return {
            "total_sessions": row["total_sessions"] or 0,
            "pending": row["pending"] or 0,
            "completed": row["completed"] or 0,
            "failed": row["failed"] or 0,
            "total_insights": insights_count,
        }

    def _row_to_session(self, row: sqlite3.Row) -> RawSession:
        """Convert a database row to a RawSession object."""
        return RawSession(
            id=row["id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            command=row["command"],
            cwd=row["cwd"],
            full_text=row["full_text"],
            status=SessionStatus(row["status"]),
            error_message=row["error_message"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    # =========================================================================
    # Insights CRUD
    # =========================================================================

    def create_insight(
        self,
        type: InsightType,
        content: str,
        session_id: int | None = None,
        embedding: list[float] | None = None,
    ) -> int:
        """Create a new insight and optionally store its embedding."""
        with self.transaction() as cursor:
            cursor.execute(
                """
                INSERT INTO insights (session_id, type, content)
                VALUES (?, ?, ?)
                """,
                (session_id, type.value, content),
            )
            insight_id = cursor.lastrowid or 0

        # Store embedding if provided and vec support is available
        if embedding and self.has_vec_support():
            self._store_embedding(insight_id, embedding)

        return insight_id

    def _store_embedding(self, insight_id: int, embedding: list[float]) -> None:
        """Store an embedding in the vector table."""
        with self.transaction() as cursor:
            cursor.execute(
                """
                INSERT INTO vec_items (insight_id, embedding)
                VALUES (?, ?)
                """,
                (insight_id, _serialize_vector(embedding)),
            )

    def get_insight(self, insight_id: int) -> Insight | None:
        """Get an insight by ID."""
        cursor = self.conn.execute(
            "SELECT * FROM insights WHERE id = ?",
            (insight_id,),
        )
        row = cursor.fetchone()
        return self._row_to_insight(row) if row else None

    def get_insights_by_session(self, session_id: int) -> list[Insight]:
        """Get all insights for a session."""
        cursor = self.conn.execute(
            "SELECT * FROM insights WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        )
        return [self._row_to_insight(row) for row in cursor.fetchall()]

    def get_recent_insights(self, limit: int = 10) -> list[Insight]:
        """Get the most recent insights."""
        cursor = self.conn.execute(
            "SELECT * FROM insights ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        return [self._row_to_insight(row) for row in cursor.fetchall()]

    def search_insights(
        self,
        query_embedding: list[float],
        limit: int = 5,
        project_filter: str | None = None,
    ) -> list[tuple[Insight, float]]:
        """Search insights by vector similarity.

        Args:
            query_embedding: The embedding vector to search for
            limit: Maximum number of results
            project_filter: Optional project directory to filter by
        """
        if not self.has_vec_support():
            # Fallback: return recent insights
            return [(i, 0.0) for i in self.get_recent_insights(limit)]

        # sqlite-vec requires 'k = ?' in the MATCH clause for KNN queries
        # Build query with optional project filter
        if project_filter:
            cursor = self.conn.execute(
                """
                SELECT 
                    i.*,
                    v.distance
                FROM vec_items v
                JOIN insights i ON i.id = v.insight_id
                LEFT JOIN raw_sessions s ON i.session_id = s.id
                WHERE v.embedding MATCH ?
                  AND k = ?
                  AND (s.cwd LIKE ? OR s.cwd IS NULL)
                ORDER BY v.distance
                """,
                (_serialize_vector(query_embedding), limit, f"{project_filter}%"),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT 
                    i.*,
                    v.distance
                FROM vec_items v
                JOIN insights i ON i.id = v.insight_id
                WHERE v.embedding MATCH ?
                  AND k = ?
                ORDER BY v.distance
                """,
                (_serialize_vector(query_embedding), limit),
            )

        results = []
        for row in cursor.fetchall():
            insight = self._row_to_insight(row)
            distance = row["distance"]
            # Convert distance to similarity (1 - distance for cosine)
            similarity = 1.0 - distance
            results.append((insight, similarity))

        return results

    def search_insights_by_text(
        self,
        query: str,
        limit: int = 10,
        project_filter: str | None = None,
    ) -> list[Insight]:
        """Fallback text search for insights (when vec not available).

        Args:
            query: Text to search for
            limit: Maximum number of results
            project_filter: Optional project directory to filter by
        """
        if project_filter:
            cursor = self.conn.execute(
                """
                SELECT i.* FROM insights i
                LEFT JOIN raw_sessions s ON i.session_id = s.id
                WHERE i.content LIKE ?
                  AND (s.cwd LIKE ? OR s.cwd IS NULL)
                ORDER BY i.created_at DESC
                LIMIT ?
                """,
                (f"%{query}%", f"{project_filter}%", limit),
            )
        else:
            cursor = self.conn.execute(
                """
                SELECT * FROM insights 
                WHERE content LIKE ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (f"%{query}%", limit),
            )
        return [self._row_to_insight(row) for row in cursor.fetchall()]

    def _row_to_insight(self, row: sqlite3.Row) -> Insight:
        """Convert a database row to an Insight object."""
        return Insight(
            id=row["id"],
            session_id=row["session_id"],
            type=InsightType(row["type"]),
            content=row["content"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
