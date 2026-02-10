"""Tests for the LLM client."""

import json

import pytest

from devmem.core.llm import OllamaClient, InsightItem


class TestInsightParsing:
    """Tests for parsing LLM responses."""

    def test_parse_valid_json(self):
        """Test parsing valid JSON response."""
        client = OllamaClient()

        response = json.dumps([
            {"type": "PREFERENCE", "content": "Use dark mode"},
            {"type": "DECISION", "content": "Switch to PostgreSQL"},
        ])

        insights = client._parse_insights(response)
        assert len(insights) == 2
        assert insights[0].type == "PREFERENCE"
        assert insights[0].content == "Use dark mode"

    def test_parse_json_with_markdown(self):
        """Test parsing JSON wrapped in markdown code blocks."""
        client = OllamaClient()

        response = """```json
[
  {"type": "PREFERENCE", "content": "Test"}
]
```"""

        insights = client._parse_insights(response)
        assert len(insights) == 1
        assert insights[0].content == "Test"

    def test_parse_empty_list(self):
        """Test parsing empty list response."""
        client = OllamaClient()

        response = "[]"
        insights = client._parse_insights(response)
        assert len(insights) == 0

    def test_parse_invalid_json(self):
        """Test parsing invalid JSON returns empty list."""
        client = OllamaClient()

        response = "This is not valid JSON"
        insights = client._parse_insights(response)
        assert len(insights) == 0

    def test_parse_normalizes_error_fix(self):
        """Test that ERROR_FIX is normalized to FIX."""
        client = OllamaClient()

        response = json.dumps([
            {"type": "ERROR_FIX", "content": "Fixed the bug"},
        ])

        insights = client._parse_insights(response)
        assert len(insights) == 1
        assert insights[0].type == "FIX"

    def test_parse_filters_invalid_types(self):
        """Test that invalid types are filtered out."""
        client = OllamaClient()

        response = json.dumps([
            {"type": "INVALID", "content": "Should be ignored"},
            {"type": "PREFERENCE", "content": "Should be kept"},
        ])

        insights = client._parse_insights(response)
        assert len(insights) == 1
        assert insights[0].type == "PREFERENCE"

    def test_parse_json_in_text(self):
        """Test extracting JSON from surrounding text."""
        client = OllamaClient()

        response = """Here is the analysis:
[{"type": "DECISION", "content": "Chose FastAPI"}]
That's all I found."""

        insights = client._parse_insights(response)
        assert len(insights) == 1
        assert insights[0].content == "Chose FastAPI"
