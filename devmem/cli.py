"""
DevMem CLI - A persistent memory layer for local development.

This module provides the main CLI interface using Typer.
Commands:
    - run: Wrap and capture a terminal command
    - sync: Process pending sessions with Ollama
    - serve: Start the MCP server
    - status: Show database statistics
    - init: Initialize the database
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

# Note: Heavy imports (fastembed, ollama, etc.) are done lazily in functions
# to ensure CLI startup is fast (<100ms)

app = typer.Typer(
    name="devmem",
    help="A persistent memory layer for local development.",
    add_completion=False,
    no_args_is_help=True,
)

console = Console()
error_console = Console(stderr=True)


# =============================================================================
# Database Initialization
# =============================================================================


@app.command()
def init(
    force: bool = typer.Option(False, "--force", "-f", help="Reinitialize if exists"),
) -> None:
    """Initialize the DevMem database."""
    from devmem.config import get_config
    from devmem.db import Database

    config = get_config()
    config.ensure_dirs()

    db_path = config.database.path

    if db_path.exists() and not force:
        console.print(f"[yellow]Database already exists at {db_path}[/yellow]")
        console.print("Use --force to reinitialize.")
        return

    db = Database(db_path)
    db.initialize()
    db.close()

    console.print(f"[green]✓ Database initialized at {db_path}[/green]")

    # Check vector support
    db = Database(db_path)
    if db.has_vec_support():
        console.print("[green]✓ sqlite-vec extension loaded[/green]")
    else:
        console.print(
            "[yellow]⚠ sqlite-vec not available. Install with: pip install sqlite-vec[/yellow]"
        )
    db.close()


# =============================================================================
# Run Command (PTY Wrapper)
# =============================================================================


@app.command()
def run(
    command: str = typer.Argument(..., help="Command to run and capture"),
    no_capture: bool = typer.Option(
        False, "--no-capture", help="Run without capturing"
    ),
) -> None:
    """Wrap and capture a terminal command."""
    from devmem.config import get_config
    from devmem.core.wrapper import run_command
    from devmem.db import Database

    if no_capture:
        # Just run the command directly without capturing
        os.system(command)
        return

    cwd = os.getcwd()

    # Ensure database is initialized
    config = get_config()
    config.ensure_dirs()

    db = Database()
    try:
        db.initialize()
    except Exception as e:
        error_console.print(f"[red]Failed to initialize database: {e}[/red]")
        raise typer.Exit(1)

    # Run the command with PTY capture
    try:
        exit_code, captured_output = run_command(command, cwd=cwd)
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted[/yellow]")
        raise typer.Exit(130)
    except Exception as e:
        error_console.print(f"[red]Error running command: {e}[/red]")
        raise typer.Exit(1)

    # Save the captured session
    try:
        session_id = db.create_session(
            command=command,
            cwd=cwd,
            full_text=captured_output,
        )
        console.print(
            f"\n[dim]💾 Session #{session_id} captured. "
            f"Run 'devmem sync' to process.[/dim]"
        )
    except Exception as e:
        error_console.print(f"[red]Failed to save session: {e}[/red]")

    db.close()
    raise typer.Exit(exit_code)


# =============================================================================
# Sync Command (LLM Processing)
# =============================================================================


@app.command()
def sync(
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would be processed"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Verbose output"),
) -> None:
    """Process pending sessions with Ollama."""
    from devmem.config import get_config
    from devmem.db import Database, InsightType, SessionStatus

    # Lazy imports for performance
    from devmem.core.llm import OllamaClient, OllamaError
    from devmem.core.embedding import get_embedder

    config = get_config()
    db = Database()

    try:
        db.initialize()
    except Exception as e:
        error_console.print(f"[red]Failed to initialize database: {e}[/red]")
        raise typer.Exit(1)

    # Get pending sessions
    pending = db.get_pending_sessions()

    if not pending:
        console.print("[green]✓ No pending sessions to process.[/green]")
        db.close()
        return

    console.print(f"[blue]Found {len(pending)} pending session(s).[/blue]")

    if dry_run:
        for session in pending:
            size = len(session.full_text) if session.full_text else 0
            console.print(f"  #{session.id}: {session.command} ({size} bytes)")
        db.close()
        return

    # Check Ollama availability
    llm = OllamaClient()
    if not llm.is_available():
        error_console.print(
            f"[red]✗ Ollama is not running at {config.ollama.base_url}[/red]"
        )
        error_console.print("  Start Ollama with: ollama serve")
        db.close()
        raise typer.Exit(1)

    console.print(f"[green]✓ Connected to Ollama ({config.ollama.model})[/green]")

    # Initialize embedder
    with console.status("[bold blue]Loading embedding model...[/bold blue]"):
        try:
            embedder = get_embedder()
            # Warm up the model with a test embedding
            _ = embedder.embed("test")
        except Exception as e:
            error_console.print(f"[red]Failed to load embedding model: {e}[/red]")
            error_console.print("  Install with: pip install fastembed")
            db.close()
            raise typer.Exit(1)

    console.print("[green]✓ Embedding model loaded[/green]")

    # Process each session
    total_insights = 0

    for session in pending:
        console.print(f"\n[bold]Processing session #{session.id}...[/bold]")

        if not session.full_text:
            console.print("  [yellow]Skipping: No content[/yellow]")
            db.update_session_status(session.id, SessionStatus.COMPLETED)
            continue

        # Decode the session log
        try:
            session_text = session.full_text.decode("utf-8", errors="replace")
        except Exception:
            session_text = str(session.full_text)

        if verbose:
            console.print(f"  [dim]Content length: {len(session_text)} chars[/dim]")

        # Mark as processing
        db.update_session_status(session.id, SessionStatus.PROCESSING)

        # Call Ollama for summarization
        try:
            with console.status("[bold blue]Analyzing with LLM...[/bold blue]"):
                insights = llm.summarize_session(session_text)
        except OllamaError as e:
            error_console.print(f"  [red]LLM error: {e}[/red]")
            db.update_session_status(
                session.id, SessionStatus.FAILED, error_message=str(e)
            )
            continue

        if not insights:
            console.print("  [dim]No notable insights extracted[/dim]")
            db.update_session_status(session.id, SessionStatus.COMPLETED)
            continue

        console.print(f"  [green]Extracted {len(insights)} insight(s):[/green]")

        # Store insights with embeddings
        for insight in insights:
            try:
                # Generate embedding
                embedding = embedder.embed(insight.content)

                # Map type string to enum
                insight_type = InsightType(insight.type)

                # Save to database
                insight_id = db.create_insight(
                    type=insight_type,
                    content=insight.content,
                    session_id=session.id,
                    embedding=embedding,
                )

                console.print(f"    [{insight.type}] {insight.content}")
                total_insights += 1

            except Exception as e:
                if verbose:
                    error_console.print(f"    [red]Failed to save insight: {e}[/red]")

        # Mark session as completed
        db.update_session_status(session.id, SessionStatus.COMPLETED)

        # Optional: Clear large session content to save space
        if session.full_text and len(session.full_text) > 1_000_000:  # > 1MB
            db.clear_session_content(session.id)
            if verbose:
                console.print("  [dim]Cleared large content to save space[/dim]")

    console.print(f"\n[green]✓ Sync complete. {total_insights} insights saved.[/green]")
    db.close()


# =============================================================================
# Serve Command (MCP Server)
# =============================================================================


@app.command()
def serve() -> None:
    """Start the MCP server for AI agents."""
    import asyncio
    from devmem.server import run_server

    # Ensure database is initialized
    from devmem.config import get_config
    from devmem.db import Database

    config = get_config()
    config.ensure_dirs()

    db = Database()
    db.initialize()
    db.close()

    console.print("[green]Starting DevMem MCP server...[/green]")
    console.print("[dim]Press Ctrl+C to stop[/dim]\n")

    try:
        asyncio.run(run_server())
    except KeyboardInterrupt:
        console.print("\n[yellow]Server stopped.[/yellow]")


# =============================================================================
# Status Command
# =============================================================================


@app.command()
def status() -> None:
    """Show database statistics."""
    from devmem.config import get_config
    from devmem.db import Database

    config = get_config()

    if not config.database.path.exists():
        console.print("[yellow]Database not initialized.[/yellow]")
        console.print(f"Run 'devmem init' to create at {config.database.path}")
        return

    db = Database()

    try:
        stats = db.get_session_stats()
    except Exception as e:
        error_console.print(f"[red]Error reading database: {e}[/red]")
        return

    # Create stats table
    table = Table(title="DevMem Status")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")

    table.add_row("Database Path", str(config.database.path))
    table.add_row("Total Sessions", str(stats["total_sessions"]))
    table.add_row("Pending", str(stats["pending"]))
    table.add_row("Completed", str(stats["completed"]))
    table.add_row("Failed", str(stats["failed"]))
    table.add_row("Total Insights", str(stats["total_insights"]))
    table.add_row("Vector Support", "Yes" if db.has_vec_support() else "No")

    console.print(table)
    db.close()


# =============================================================================
# Search Command
# =============================================================================


@app.command()
def search(
    query: str = typer.Argument(..., help="Search query"),
    limit: int = typer.Option(5, "--limit", "-n", help="Number of results"),
    project: Optional[str] = typer.Option(
        None, "--project", "-p", help="Filter by project directory"
    ),
) -> None:
    """Search memories.

    Examples:
        devmem search "database config"
        devmem search "docker" --project ~/projects/myapp
        devmem search "fix" -n 10
    """
    from devmem.db import Database
    from devmem.core.embedding import get_embedder

    db = Database()

    # Normalize project path if provided
    project_filter = None
    if project:
        project_filter = os.path.abspath(os.path.expanduser(project))
        console.print(f"[dim]Filtering by project: {project_filter}[/dim]\n")

    if not db.has_vec_support():
        # Fallback to text search
        results = db.search_insights_by_text(query, limit=limit, project_filter=project_filter)
        if not results:
            console.print("[yellow]No results found.[/yellow]")
            db.close()
            return

        console.print(f"[green]Found {len(results)} results (text search):[/green]\n")
        for insight in results:
            project_info = f" [dim]({insight.project_cwd})[/dim]" if hasattr(insight, 'project_cwd') and insight.project_cwd else ""
            console.print(f"[{insight.type}] {insight.content}{project_info}")
        db.close()
        return

    # Vector search
    with console.status("[bold blue]Loading embedding model...[/bold blue]"):
        embedder = get_embedder()
        query_embedding = embedder.embed(query)

    results = db.search_insights(query_embedding, limit=limit, project_filter=project_filter)

    if not results:
        console.print("[yellow]No results found.[/yellow]")
        db.close()
        return

    console.print(f"[green]Found {len(results)} results:[/green]\n")
    for insight, similarity in results:
        score = f"{similarity:.3f}" if similarity > 0 else "N/A"
        console.print(f"[{insight.type}] (score: {score}) {insight.content}")

    db.close()


# =============================================================================
# Config Command
# =============================================================================


@app.command()
def config(
    show: bool = typer.Option(True, "--show", help="Show current config"),
    create: bool = typer.Option(False, "--create", help="Create default config file"),
) -> None:
    """Manage DevMem configuration."""
    from devmem.config import get_config, DEFAULT_CONFIG_PATH

    if create:
        cfg = get_config()
        cfg.save()
        console.print(f"[green]✓ Config saved to {DEFAULT_CONFIG_PATH}[/green]")
        return

    cfg = get_config()

    table = Table(title="DevMem Configuration")
    table.add_column("Setting", style="cyan")
    table.add_column("Value", style="green")

    table.add_row("Database Path", str(cfg.database.path))
    table.add_row("Ollama URL", cfg.ollama.base_url)
    table.add_row("Ollama Model", cfg.ollama.model)
    table.add_row("Embedding Model", cfg.embedding.model)
    table.add_row("MCP Host", cfg.mcp.host)
    table.add_row("MCP Port", str(cfg.mcp.port))

    console.print(table)


# =============================================================================
# Version
# =============================================================================


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        from devmem import __version__
        console.print(f"devmem {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        "-V",
        callback=version_callback,
        is_eager=True,
        help="Show version and exit",
    ),
) -> None:
    """DevMem - A persistent memory layer for local development."""
    pass


if __name__ == "__main__":
    app()
