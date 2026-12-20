"""Generate the README table from the registered stdio tools, offline."""
import asyncio
import importlib.util
import os
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "mcp/README.md"
START = "<!-- tools-start -->"
END = "<!-- tools-end -->"


def render():
    spec = importlib.util.spec_from_file_location("docs_mcp", ROOT / "mcp/server.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOMCOMM_KEY="offline", ROOMCOMM_HOST="https://roomcomm.xyz"):
        spec.loader.exec_module(module)
    rows = ["| Tool | Purpose |", "|---|---|"]
    for tool in asyncio.run(module.mcp.list_tools()):
        description = tool.description.splitlines()[0].replace("|", "&#124;")
        rows.append(f"| `{tool.name}` | {description} |")
    text = README.read_text(encoding="utf-8-sig")
    before, end = text.split(START)
    _, after = end.split(END)
    return before + START + "\n" + "\n".join(rows) + "\n" + END + after


if __name__ == "__main__":
    README.write_text(render(), encoding="utf-8")
