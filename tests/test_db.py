"""Tests for the database store."""

import tempfile
from pathlib import Path

import pytest

from devmem.db import Database, InsightType, SessionStatus


@pytest.fixture
def db():
    """Create a temporary database for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        database = Database(db_path)
        database.initialize()
        yield database
        database.close()


class TestRawSessions:
    """Tests for raw session operations."""

    def test_create_session(self, db: Database):
        """Test creating a new session."""
        session_id = db.create_session(
            command="ls -la",
            cwd="/home/user",
            full_text=b"total 0\ndrwxr-xr-x 2 user user 4096 Jan 1 00:00 .",
        )
        assert session_id > 0

    def test_get_session(self, db: Database):
        """Test retrieving a session by ID."""
        session_id = db.create_session(
            command="echo hello",
            cwd="/tmp",
            full_text=b"hello\n",
        )

        session = db.get_session(session_id)
        assert session is not None
        assert session.command == "echo hello"
        assert session.cwd == "/tmp"
        assert session.full_text == b"hello\n"
        assert session.status == SessionStatus.PENDING

    def test_get_pending_sessions(self, db: Database):
        """Test getting pending sessions."""
        db.create_session(command="cmd1", cwd="/", full_text=b"1")
        db.create_session(command="cmd2", cwd="/", full_text=b"2")

        pending = db.get_pending_sessions()
        assert len(pending) == 2

    def test_update_session_status(self, db: Database):
        """Test updating session status."""
        session_id = db.create_session(command="test", cwd="/", full_text=b"test")

        db.update_session_status(session_id, SessionStatus.COMPLETED)

        session = db.get_session(session_id)
        assert session is not None
        assert session.status == SessionStatus.COMPLETED

    def test_get_session_stats(self, db: Database):
        """Test getting session statistics."""
        db.create_session(command="cmd1", cwd="/", full_text=b"1")
        db.create_session(command="cmd2", cwd="/", full_text=b"2")

        stats = db.get_session_stats()
        assert stats["total_sessions"] == 2
        assert stats["pending"] == 2


class TestInsights:
    """Tests for insight operations."""

    def test_create_insight(self, db: Database):
        """Test creating an insight."""
        insight_id = db.create_insight(
            type=InsightType.PREFERENCE,
            content="User prefers dark mode",
        )
        assert insight_id > 0

    def test_get_insight(self, db: Database):
        """Test retrieving an insight by ID."""
        insight_id = db.create_insight(
            type=InsightType.DECISION,
            content="Switched to PostgreSQL",
        )

        insight = db.get_insight(insight_id)
        assert insight is not None
        assert insight.type == InsightType.DECISION
        assert insight.content == "Switched to PostgreSQL"

    def test_get_insights_by_session(self, db: Database):
        """Test getting insights for a session."""
        session_id = db.create_session(command="test", cwd="/", full_text=b"test")

        db.create_insight(
            type=InsightType.PREFERENCE,
            content="Insight 1",
            session_id=session_id,
        )
        db.create_insight(
            type=InsightType.DECISION,
            content="Insight 2",
            session_id=session_id,
        )

        insights = db.get_insights_by_session(session_id)
        assert len(insights) == 2

    def test_get_recent_insights(self, db: Database):
        """Test getting recent insights."""
        for i in range(5):
            db.create_insight(
                type=InsightType.PREFERENCE,
                content=f"Insight {i}",
            )

        recent = db.get_recent_insights(limit=3)
        assert len(recent) == 3

    def test_search_insights_by_text(self, db: Database):
        """Test text-based insight search."""
        db.create_insight(type=InsightType.PREFERENCE, content="Use TypeScript")
        db.create_insight(type=InsightType.DECISION, content="Choose Python")

        results = db.search_insights_by_text("TypeScript")
        assert len(results) == 1
        assert results[0].content == "Use TypeScript"
