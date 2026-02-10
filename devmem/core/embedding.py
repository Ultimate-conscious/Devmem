"""
FastEmbed wrapper for DevMem.

Provides lazy-loaded embedding generation using the BAAI/bge-small-en-v1.5 model.
This module is designed to be imported only when needed to keep CLI startup fast.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from devmem.config import get_config

if TYPE_CHECKING:
    from fastembed import TextEmbedding


class Embedder:
    """
    Lazy-loaded embedding generator.

    Uses FastEmbed with BAAI/bge-small-en-v1.5 model (384 dimensions).
    The model is only loaded when first embedding is requested.
    """

    def __init__(self, model_name: str | None = None) -> None:
        """
        Initialize the embedder.

        Args:
            model_name: Model to use (default: from config)
        """
        self.model_name = model_name or get_config().embedding.model
        self._model: TextEmbedding | None = None

    @property
    def model(self) -> TextEmbedding:
        """Lazy-load the embedding model."""
        if self._model is None:
            # Import here to keep CLI startup fast
            from fastembed import TextEmbedding

            cache_dir = get_config().embedding.cache_dir
            self._model = TextEmbedding(
                model_name=self.model_name,
                cache_dir=str(cache_dir) if cache_dir else None,
            )
        return self._model

    def embed(self, text: str) -> list[float]:
        """
        Generate embedding for a single text.

        Args:
            text: The text to embed

        Returns:
            List of floats (384 dimensions for bge-small-en-v1.5)
        """
        # FastEmbed expects a list, returns a generator
        embeddings = list(self.model.embed([text]))
        return embeddings[0].tolist()

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """
        Generate embeddings for multiple texts.

        Args:
            texts: List of texts to embed

        Returns:
            List of embeddings
        """
        if not texts:
            return []

        embeddings = list(self.model.embed(texts))
        return [e.tolist() for e in embeddings]

    @property
    def dimensions(self) -> int:
        """Get the embedding dimensions for the current model."""
        # Known dimensions for common models
        dims = {
            "BAAI/bge-small-en-v1.5": 384,
            "BAAI/bge-base-en-v1.5": 768,
            "BAAI/bge-large-en-v1.5": 1024,
        }
        return dims.get(self.model_name, 384)


# Global embedder instance (lazy loaded)
_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    """Get the global embedder instance."""
    global _embedder
    if _embedder is None:
        _embedder = Embedder()
    return _embedder


def embed_text(text: str) -> list[float]:
    """
    Convenience function to embed a single text.

    Args:
        text: The text to embed

    Returns:
        Embedding vector
    """
    return get_embedder().embed(text)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Convenience function to embed multiple texts.

    Args:
        texts: List of texts to embed

    Returns:
        List of embedding vectors
    """
    return get_embedder().embed_batch(texts)
