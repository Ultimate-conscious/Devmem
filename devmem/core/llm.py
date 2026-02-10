"""
Ollama LLM client for DevMem.

Provides async and sync interfaces to the local Ollama API for session summarization.
This module is designed to be imported only when needed to keep CLI startup fast.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from devmem.config import get_config


# System prompt for session summarization
SUMMARIZATION_SYSTEM_PROMPT = """You are a technical log analyzer. Your output must be strict JSON.

Input: A raw terminal session log.
Goal: Extract permanent knowledge for a software developer.

Rules:
1. **Ignore:** Progress bars, installation logs, simple syntax errors, conversational filler ("Hello", "Thank you").
2. **Extract:**
   * `DECISION`: Architectural choices (e.g., "Chose FastAPI over Flask").
   * `PREFERENCE`: User constraints (e.g., "User wants type hints everywhere").
   * `FIX`: Non-trivial bug fixes (e.g., "Fixed race condition in DB pool").
3. **Format:** Return ONLY a JSON list. No markdown formatting, no explanations.
4. **Constraint:** Keep each item under 2 sentences. Focus on intent and outcome, not code.
5. **Empty:** If nothing notable happened, return an empty list: []

Output format example:
[
  {"type": "PREFERENCE", "content": "User enforces 'const' over 'var' via linter rules."},
  {"type": "DECISION", "content": "Switched from REST to GraphQL for the API layer."}
]"""


@dataclass
class InsightItem:
    """An extracted insight from a session log."""

    type: str  # PREFERENCE, DECISION, FIX
    content: str


class OllamaError(Exception):
    """Exception raised for Ollama API errors."""

    pass


class OllamaClient:
    """
    Client for the local Ollama API.

    Provides methods to check availability and generate completions.
    """

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> None:
        """
        Initialize the Ollama client.

        Args:
            base_url: Ollama API base URL (default: from config)
            model: Model to use (default: from config)
            timeout: Request timeout in seconds (default: from config)
        """
        config = get_config().ollama
        self.base_url = (base_url or config.base_url).rstrip("/")
        self.model = model or config.model
        self.timeout = timeout or config.timeout

    def is_available(self) -> bool:
        """Check if Ollama is running and accessible."""
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(f"{self.base_url}/api/tags")
                return response.status_code == 200
        except Exception:
            return False

    async def is_available_async(self) -> bool:
        """Async check if Ollama is running."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                return response.status_code == 200
        except Exception:
            return False

    def list_models(self) -> list[str]:
        """List available models."""
        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                data = response.json()
                return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []

    def generate(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.1,
    ) -> str:
        """
        Generate a completion using Ollama.

        Args:
            prompt: The user prompt
            system: System prompt (optional)
            temperature: Sampling temperature

        Returns:
            Generated text response

        Raises:
            OllamaError: If the API call fails
        """
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "messages": messages,
                        "stream": False,
                        "options": {
                            "temperature": temperature,
                        },
                    },
                )
                response.raise_for_status()
                data = response.json()
                return data.get("message", {}).get("content", "")
        except httpx.TimeoutException:
            raise OllamaError(f"Request timed out after {self.timeout}s")
        except httpx.HTTPStatusError as e:
            raise OllamaError(f"HTTP error: {e.response.status_code}")
        except Exception as e:
            raise OllamaError(f"Failed to connect to Ollama: {e}")

    async def generate_async(
        self,
        prompt: str,
        system: str | None = None,
        temperature: float = 0.1,
    ) -> str:
        """Async version of generate."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "messages": messages,
                        "stream": False,
                        "options": {
                            "temperature": temperature,
                        },
                    },
                )
                response.raise_for_status()
                data = response.json()
                return data.get("message", {}).get("content", "")
        except httpx.TimeoutException:
            raise OllamaError(f"Request timed out after {self.timeout}s")
        except httpx.HTTPStatusError as e:
            raise OllamaError(f"HTTP error: {e.response.status_code}")
        except Exception as e:
            raise OllamaError(f"Failed to connect to Ollama: {e}")

    def summarize_session(self, session_log: str) -> list[InsightItem]:
        """
        Summarize a terminal session log and extract insights.

        Args:
            session_log: The raw terminal session text

        Returns:
            List of extracted insights

        Raises:
            OllamaError: If the API call fails
        """
        # Truncate very long logs to avoid context limits
        max_length = 50000  # ~12k tokens
        if len(session_log) > max_length:
            session_log = session_log[:max_length] + "\n\n[...truncated...]"

        response = self.generate(
            prompt=session_log,
            system=SUMMARIZATION_SYSTEM_PROMPT,
            temperature=0.1,
        )

        return self._parse_insights(response)

    async def summarize_session_async(self, session_log: str) -> list[InsightItem]:
        """Async version of summarize_session."""
        max_length = 50000
        if len(session_log) > max_length:
            session_log = session_log[:max_length] + "\n\n[...truncated...]"

        response = await self.generate_async(
            prompt=session_log,
            system=SUMMARIZATION_SYSTEM_PROMPT,
            temperature=0.1,
        )

        return self._parse_insights(response)

    def _parse_insights(self, response: str) -> list[InsightItem]:
        """Parse JSON insights from LLM response."""
        # Clean up common issues with LLM JSON output
        text = response.strip()

        # Remove markdown code blocks
        text = re.sub(r"```json\s*", "", text)
        text = re.sub(r"```\s*", "", text)

        # Try to find JSON array
        match = re.search(r"\[[\s\S]*\]", text)
        if match:
            text = match.group(0)

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Return empty list on parse failure
            return []

        if not isinstance(data, list):
            return []

        insights = []
        for item in data:
            if isinstance(item, dict):
                item_type = item.get("type", "").upper()
                content = item.get("content", "")

                # Normalize type names
                if item_type in ("PREFERENCE", "DECISION", "FIX", "ERROR_FIX"):
                    if item_type == "ERROR_FIX":
                        item_type = "FIX"
                    insights.append(InsightItem(type=item_type, content=content))

        return insights


# Global client instance
_client: OllamaClient | None = None


def get_ollama_client() -> OllamaClient:
    """Get the global Ollama client instance."""
    global _client
    if _client is None:
        _client = OllamaClient()
    return _client
