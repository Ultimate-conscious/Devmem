"""
Configuration management for DevMem.

Handles loading and saving configuration from ~/.devmem/config.toml
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Default paths
DEFAULT_DEVMEM_DIR = Path.home() / ".devmem"
DEFAULT_DB_PATH = DEFAULT_DEVMEM_DIR / "sessions.db"
DEFAULT_CONFIG_PATH = DEFAULT_DEVMEM_DIR / "config.toml"


@dataclass
class DatabaseConfig:
    """Database configuration."""

    path: Path = field(default_factory=lambda: DEFAULT_DB_PATH)


@dataclass
class OllamaConfig:
    """Ollama LLM configuration."""

    base_url: str = "http://localhost:11434"
    model: str = "llama3"
    timeout: float = 120.0


@dataclass
class EmbeddingConfig:
    """Embedding model configuration."""

    model: str = "BAAI/bge-small-en-v1.5"
    cache_dir: Path | None = None


@dataclass
class MCPConfig:
    """MCP server configuration."""

    host: str = "localhost"
    port: int = 8765


@dataclass
class Config:
    """Main configuration container."""

    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    embedding: EmbeddingConfig = field(default_factory=EmbeddingConfig)
    mcp: MCPConfig = field(default_factory=MCPConfig)

    @classmethod
    def load(cls, config_path: Path | None = None) -> Config:
        """Load configuration from TOML file or return defaults."""
        config = cls()

        # Check environment variables for overrides
        if ollama_url := os.environ.get("DEVMEM_OLLAMA_URL"):
            config.ollama.base_url = ollama_url

        if ollama_model := os.environ.get("DEVMEM_OLLAMA_MODEL"):
            config.ollama.model = ollama_model

        if db_path := os.environ.get("DEVMEM_DB_PATH"):
            config.database.path = Path(db_path)

        # Load from config file if it exists
        path = config_path or DEFAULT_CONFIG_PATH
        if path.exists():
            config = cls._load_from_toml(path, config)

        return config

    @classmethod
    def _load_from_toml(cls, path: Path, defaults: Config) -> Config:
        """Parse TOML config file."""
        try:
            import tomllib
        except ImportError:
            # Python < 3.11 fallback (though we require 3.12+)
            return defaults

        try:
            with open(path, "rb") as f:
                data = tomllib.load(f)
        except Exception:
            return defaults

        return cls._merge_config(data, defaults)

    @classmethod
    def _merge_config(cls, data: dict[str, Any], defaults: Config) -> Config:
        """Merge loaded config data with defaults."""
        config = defaults

        if db := data.get("database"):
            if path := db.get("path"):
                config.database.path = Path(path).expanduser()

        if ollama := data.get("ollama"):
            if url := ollama.get("base_url"):
                config.ollama.base_url = url
            if model := ollama.get("model"):
                config.ollama.model = model
            if timeout := ollama.get("timeout"):
                config.ollama.timeout = float(timeout)

        if embedding := data.get("embedding"):
            if model := embedding.get("model"):
                config.embedding.model = model
            if cache_dir := embedding.get("cache_dir"):
                config.embedding.cache_dir = Path(cache_dir).expanduser()

        if mcp := data.get("mcp"):
            if host := mcp.get("host"):
                config.mcp.host = host
            if port := mcp.get("port"):
                config.mcp.port = int(port)

        return config

    def save(self, config_path: Path | None = None) -> None:
        """Save configuration to TOML file."""
        path = config_path or DEFAULT_CONFIG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)

        content = f"""# DevMem Configuration

[database]
path = "{self.database.path}"

[ollama]
base_url = "{self.ollama.base_url}"
model = "{self.ollama.model}"
timeout = {self.ollama.timeout}

[embedding]
model = "{self.embedding.model}"

[mcp]
host = "{self.mcp.host}"
port = {self.mcp.port}
"""
        path.write_text(content)

    def ensure_dirs(self) -> None:
        """Ensure all required directories exist."""
        self.database.path.parent.mkdir(parents=True, exist_ok=True)


# Global config instance (lazy loaded)
_config: Config | None = None


def get_config() -> Config:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        _config = Config.load()
    return _config


def reset_config() -> None:
    """Reset the global configuration (useful for testing)."""
    global _config
    _config = None
