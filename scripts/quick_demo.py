"""Zero-config Quick Start smoke demo using config.example.json and bundled fixtures."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


REPO_ROOT = Path(__file__).resolve().parent.parent


async def run_demo(query: str = "Faraday") -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "study_materials_mcp.server", "stdio", "--config", str(REPO_ROOT / "config.example.json")],
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT / "src")},
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        hits = (await client.call_tool("search_content", {"query": query, "limit": 5})).structuredContent
        print(json.dumps(hits, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    term = sys.argv[1] if len(sys.argv) > 1 else "Faraday"
    asyncio.run(run_demo(term))
