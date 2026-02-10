"""Tests for configuration."""

import os
import tempfile
from pathlib import Path

import pytest

from devmem.config import Config, get_config, reset_config


@pytest.fixture(autouse=True)
def reset_global_config():
    """Reset global config before and after each test."""
    reset_config()
    yield
    reset_config()


class TestConfig:
    """Tests for configuration loading."""

    def test_default_config(self):
        """Test default configuration values."""
        config = Config()

        assert config.ollama.base_url == "http://localhost:11434"
        assert config.ollama.model == "llama3"
        assert config.embedding.model == "BAAI/bge-small-en-v1.5"

    def test_env_override(self):
        """Test environment variable overrides."""
        os.environ["DEVMEM_OLLAMA_URL"] = "http://custom:11434"
        os.environ["DEVMEM_OLLAMA_MODEL"] = "mistral"

        try:
            config = Config.load()
            assert config.ollama.base_url == "http://custom:11434"
            assert config.ollama.model == "mistral"
        finally:
            del os.environ["DEVMEM_OLLAMA_URL"]
            del os.environ["DEVMEM_OLLAMA_MODEL"]

    def test_save_and_load(self):
        """Test saving and loading config."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.toml"

            config = Config()
            config.ollama.model = "custom-model"
            config.save(config_path)

            loaded = Config.load(config_path)
            assert loaded.ollama.model == "custom-model"

    def test_ensure_dirs(self):
        """Test directory creation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "subdir" / "test.db"

            config = Config()
            config.database.path = db_path
            config.ensure_dirs()

            assert db_path.parent.exists()
