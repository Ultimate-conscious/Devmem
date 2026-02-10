"""Core module for DevMem."""

from devmem.core.wrapper import run_command
from devmem.core.embedding import get_embedder, Embedder
from devmem.core.llm import OllamaClient

__all__ = [
    "run_command",
    "get_embedder",
    "Embedder",
    "OllamaClient",
]
