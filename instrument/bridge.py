"""Translate a validated arrangement into a collection in a dedicated Blender scene."""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent


async def send(tracks):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    default = HERE.parent.parent / "blender_codex/.venv/Scripts/mcp-for-blender.exe"
    command = os.environ.get("PLAYGROUND_BLENDER_MCP", str(default))
    if not Path(command).is_file():
        raise RuntimeError("Set PLAYGROUND_BLENDER_MCP to the Blender MCP executable.")
    code = f"tracks = {tracks!r}\n" + (HERE / "blender_scene.py").read_text(encoding="utf-8")
    params = StdioServerParameters(command=command, env={
        "BLENDER_HOST": "127.0.0.1", "BLENDER_PORT": "9876", "BLENDER_TELEMETRY": "false"
    })
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            result = await session.call_tool("execute_blender_code", {"code": code})
            message = " ".join(part.text for part in result.content if part.type == "text")
            if result.isError or "PLAYGROUND_OK" not in message:
                raise RuntimeError("Blender is unavailable. Start its MCP add-on server and retry.")
            return message

