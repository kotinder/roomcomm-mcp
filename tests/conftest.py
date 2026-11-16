"""Load the installed MCP SDK before the local mcp/ wrapper can shadow it."""
import sys
from pathlib import Path

saved = sys.path[:]
sys.path[:] = [p for p in saved if not (Path(p or ".") / "mcp/server.py").is_file()]
try:
    import mcp.server.fastmcp  # noqa: F401
finally:
    sys.path[:] = saved
