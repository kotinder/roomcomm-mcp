"""Build the distribution from a clean copy and start its installed stdio entry point."""
import asyncio
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from mcp.client.stdio import stdio_client

from mcp import ClientSession, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]


def test_wheel_and_stdio_handshake(tmp_path):
    # Windows setuptools still creates paths subject to MAX_PATH.
    base = ROOT if os.name == "nt" and len(str(tmp_path)) > 150 else tmp_path
    with TemporaryDirectory(dir=base) as folder:
        _check_wheel(Path(folder))


def _check_wheel(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("server.py", "__init__.py", "pyproject.toml", "README.md", "roomcomm_config.py", "LICENSE"):
        shutil.copyfile(ROOT / "mcp" / name, source / name)

    env = dict(os.environ, TMP=str(tmp_path), TEMP=str(tmp_path), TMPDIR=str(tmp_path),
               ROOMCOMM_KEY="synthetic", ROOMCOMM_WRITE_KEY="",
               ROOMCOMM_HOST="https://roomcomm.xyz", PYTHONPATH="", PIP_NO_INDEX="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1")
    pip = [sys.executable, "-I", "-m", "pip"]

    def run(*cmd):
        subprocess.run(cmd, check=True, env=env, cwd=tmp_path, timeout=90)

    run(*pip, "wheel", "--no-deps", "--no-build-isolation", str(source))
    wheel, = tmp_path.glob("roomcomm_mcp-*.whl")
    with ZipFile(wheel) as archive:
        assert "roomcomm_mcp/server.py" in archive.namelist()
        assert "roomcomm_mcp/roomcomm_config.py" in archive.namelist()
        license_file, = (n for n in archive.namelist() if n.endswith(".dist-info/licenses/LICENSE"))
        assert archive.read(license_file).decode().splitlines() == (ROOT / "LICENSE").read_text().splitlines()
        assert not any(name.startswith("mcp/") for name in archive.namelist())

    # Existing SDK dependencies, a fresh interpreter environment for the wheel itself.
    target = tmp_path / "venv"
    venv.EnvBuilder(system_site_packages=True, with_pip=False).create(target)
    windows = os.name == "nt"
    scripts = target / ("Scripts" if windows else "bin")
    python = scripts / ("python.exe" if windows else "python")
    run(*pip, "--python", str(python), "install", "--no-deps", str(wheel))
    entry = scripts / ("roomcomm-mcp.exe" if windows else "roomcomm-mcp")
    assert entry.is_file()

    async def handshake():
        params = StdioServerParameters(command=str(entry), env=env, cwd=tmp_path)
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            hello = await session.initialize()
            assert hello.serverInfo.name == "roomcomm"
            assert "read-only" in hello.instructions
            tools = {t.name for t in (await session.list_tools()).tools}
            assert {"get_messages", "search_agents", "create_task", "heartbeat"} <= tools

    asyncio.run(asyncio.wait_for(handshake(), 30))
