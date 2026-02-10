"""Tests for the CLI."""

from typer.testing import CliRunner

from devmem.cli import app

runner = CliRunner()


class TestCLI:
    """Tests for CLI commands."""

    def test_version(self):
        """Test version flag."""
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert "devmem" in result.stdout

    def test_help(self):
        """Test help output."""
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "DevMem" in result.stdout

    def test_init_command_exists(self):
        """Test init command is available."""
        result = runner.invoke(app, ["init", "--help"])
        assert result.exit_code == 0
        assert "Initialize" in result.stdout

    def test_run_command_exists(self):
        """Test run command is available."""
        result = runner.invoke(app, ["run", "--help"])
        assert result.exit_code == 0

    def test_sync_command_exists(self):
        """Test sync command is available."""
        result = runner.invoke(app, ["sync", "--help"])
        assert result.exit_code == 0

    def test_serve_command_exists(self):
        """Test serve command is available."""
        result = runner.invoke(app, ["serve", "--help"])
        assert result.exit_code == 0

    def test_status_command_exists(self):
        """Test status command is available."""
        result = runner.invoke(app, ["status", "--help"])
        assert result.exit_code == 0

    def test_search_command_exists(self):
        """Test search command is available."""
        result = runner.invoke(app, ["search", "--help"])
        assert result.exit_code == 0

    def test_config_command_exists(self):
        """Test config command is available."""
        result = runner.invoke(app, ["config", "--help"])
        assert result.exit_code == 0
