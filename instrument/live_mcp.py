"""MCP tools for the dedicated Playground Ableton Control Surface."""
import json
import socket
import logging

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Playground Ableton", log_level="ERROR")
logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.WARNING)


@mcp.tool()
def arrangement(operation: str, owner: str, payload: dict) -> dict:
    """Prepare WAV clips, commit them at a bar boundary, or inspect playback."""
    with socket.create_connection(("127.0.0.1", 9878), timeout=3) as connection:
        connection.settimeout(20)
        connection.sendall(json.dumps(dict(operation=operation, owner=owner, payload=payload)).encode() + b"\n")
        response = connection.makefile("rb").readline(1048576)
    value = json.loads(response)
    if "error" in value:
        raise RuntimeError(value["error"])
    return value["result"]


if __name__ == "__main__":
    mcp.run()
