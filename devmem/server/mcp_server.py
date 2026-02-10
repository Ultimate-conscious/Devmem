"""
MCP Server for DevMem.

Exposes memory search and save capabilities to AI agents via Model Context Protocol.
Uses FastMCP for the server implementation.
"""

from __future__ import annotations

import asyncio
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from devmem.config import get_config
from devmem.db import Database, InsightType


def create_mcp_server() -> Server:
    """Create and configure the MCP server with DevMem tools."""
    server = Server("devmem")

    # Lazy-loaded components
    _db: Database | None = None
    _embedder: Any = None

    def get_db() -> Database:
        nonlocal _db
        if _db is None:
            _db = Database()
            _db.initialize()
        return _db

    def get_embedder() -> Any:
        nonlocal _embedder
        if _embedder is None:
            from devmem.core.embedding import get_embedder as _get_embedder
            _embedder = _get_embedder()
        return _embedder

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        """List available DevMem tools."""
        return [
            Tool(
                name="search_memory",
                description=(
                    "Search the developer's memory for relevant past decisions, "
                    "preferences, and solutions. Use this to recall what the developer "
                    "has done before or what their preferences are."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Natural language search query",
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of results (default: 5)",
                            "default": 5,
                        },
                    },
                    "required": ["query"],
                },
            ),
            Tool(
                name="save_insight",
                description=(
                    "Manually save an insight to the developer's memory. "
                    "Use this when the developer explicitly states a preference, "
                    "makes an important decision, or solves a significant problem."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "content": {
                            "type": "string",
                            "description": "The insight to save",
                        },
                        "type": {
                            "type": "string",
                            "enum": ["PREFERENCE", "DECISION", "FIX"],
                            "description": "Type of insight",
                            "default": "DECISION",
                        },
                    },
                    "required": ["content"],
                },
            ),
            Tool(
                name="list_recent",
                description=(
                    "List the most recent insights from the developer's memory."
                ),
                inputSchema={
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of results (default: 10)",
                            "default": 10,
                        },
                    },
                },
            ),
            Tool(
                name="get_stats",
                description="Get statistics about the developer's memory database.",
                inputSchema={
                    "type": "object",
                    "properties": {},
                },
            ),
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
        """Handle tool calls."""
        if name == "search_memory":
            return await _search_memory(
                query=arguments["query"],
                limit=arguments.get("limit", 5),
                db=get_db(),
                embedder=get_embedder(),
            )
        elif name == "save_insight":
            return await _save_insight(
                content=arguments["content"],
                type=arguments.get("type", "DECISION"),
                db=get_db(),
                embedder=get_embedder(),
            )
        elif name == "list_recent":
            return await _list_recent(
                limit=arguments.get("limit", 10),
                db=get_db(),
            )
        elif name == "get_stats":
            return await _get_stats(db=get_db())
        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]

    return server


async def _search_memory(
    query: str,
    limit: int,
    db: Database,
    embedder: Any,
) -> list[TextContent]:
    """Search memory using vector similarity."""
    try:
        # Run embedding in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        query_embedding = await loop.run_in_executor(
            None,
            embedder.embed,
            query,
        )

        # Search for similar insights
        results = db.search_insights(query_embedding, limit=limit)

        if not results:
            return [TextContent(
                type="text",
                text="No relevant memories found.",
            )]

        # Format results
        lines = [f"Found {len(results)} relevant memories:\n"]
        for insight, similarity in results:
            score = f"{similarity:.2f}" if similarity > 0 else "N/A"
            lines.append(f"[{insight.type}] (score: {score}) {insight.content}")

        return [TextContent(type="text", text="\n".join(lines))]

    except Exception as e:
        return [TextContent(
            type="text",
            text=f"Error searching memory: {e}",
        )]


async def _save_insight(
    content: str,
    type: str,
    db: Database,
    embedder: Any,
) -> list[TextContent]:
    """Save an insight to memory."""
    try:
        # Validate type
        insight_type = InsightType(type.upper())

        # Generate embedding
        loop = asyncio.get_event_loop()
        embedding = await loop.run_in_executor(
            None,
            embedder.embed,
            content,
        )

        # Save to database
        insight_id = db.create_insight(
            type=insight_type,
            content=content,
            embedding=embedding,
        )

        return [TextContent(
            type="text",
            text=f"✓ Saved insight #{insight_id}: [{type}] {content}",
        )]

    except ValueError:
        return [TextContent(
            type="text",
            text=f"Invalid insight type: {type}. Use PREFERENCE, DECISION, or FIX.",
        )]
    except Exception as e:
        return [TextContent(
            type="text",
            text=f"Error saving insight: {e}",
        )]


async def _list_recent(limit: int, db: Database) -> list[TextContent]:
    """List recent insights."""
    try:
        insights = db.get_recent_insights(limit=limit)

        if not insights:
            return [TextContent(
                type="text",
                text="No insights found.",
            )]

        lines = [f"Recent {len(insights)} memories:\n"]
        for insight in insights:
            date = insight.created_at.strftime("%Y-%m-%d")
            lines.append(f"[{date}] [{insight.type}] {insight.content}")

        return [TextContent(type="text", text="\n".join(lines))]

    except Exception as e:
        return [TextContent(
            type="text",
            text=f"Error listing insights: {e}",
        )]


async def _get_stats(db: Database) -> list[TextContent]:
    """Get database statistics."""
    try:
        stats = db.get_session_stats()

        lines = [
            "DevMem Statistics:",
            f"  Total sessions: {stats['total_sessions']}",
            f"  Pending: {stats['pending']}",
            f"  Completed: {stats['completed']}",
            f"  Failed: {stats['failed']}",
            f"  Total insights: {stats['total_insights']}",
            f"  Vector support: {'Yes' if db.has_vec_support() else 'No'}",
        ]

        return [TextContent(type="text", text="\n".join(lines))]

    except Exception as e:
        return [TextContent(
            type="text",
            text=f"Error getting stats: {e}",
        )]


async def run_server() -> None:
    """Run the MCP server using stdio transport."""
    server = create_mcp_server()

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


def main() -> None:
    """Entry point for running the server directly."""
    asyncio.run(run_server())


if __name__ == "__main__":
    main()
