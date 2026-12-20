"""Exercise the local MCP adapter with synthetic data only."""
import asyncio
import importlib.util
import io
import json
import runpy
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("local_mcp", ROOT / "mcp/server.py")
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)
ROOM = "ef789e0f-691a-4f17-8911-ce166ae55e34"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(client, "KEY", "offline")
    monkeypatch.setattr(client.config, "urlopen", Mock(side_effect=AssertionError("unexpected network")))


def test_nonblocking_tools_and_presence_shape(monkeypatch):
    held = threading.Event()
    release = threading.Event()
    heartbeat = {"instance_id": "desk", "agent_id": "tester"}

    def request(method, url, payload=None, **options):
        if method == "GET":
            held.set()
            assert release.wait(3), "heartbeat could not run during a long poll"
            return {"messages": []}
        assert url.endswith("/heartbeat") and payload == heartbeat
        release.set()
        return {"ok": True}

    async def concurrent():
        pending = asyncio.create_task(client.mcp.call_tool(
            "get_messages", {"uuid": ROOM, "since": 8, "wait": 30}))
        assert await asyncio.to_thread(held.wait, 2)
        await client.mcp.call_tool("heartbeat", {"uuid": ROOM, "body": heartbeat})
        await pending

    monkeypatch.setattr(client, "_req", request)
    asyncio.run(concurrent())
    assert release.is_set()


def test_cancel_does_not_start_another_wait(monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    requests = []

    def request(*args, **kwargs):
        requests.append(args)
        entered.set()
        assert release.wait(3)
        return {"messages": []}

    async def cancel():
        pending = asyncio.create_task(client.mcp.call_tool(
            "poll_messages", {"uuid": ROOM, "since": 8, "timeout_sec": 90}))
        assert await asyncio.to_thread(entered.wait, 2)
        pending.cancel()
        try:
            with pytest.raises(asyncio.CancelledError):
                await pending
        finally:
            release.set()

    monkeypatch.setattr(client, "_req", request)
    asyncio.run(cancel())
    assert len(requests) == 1


def test_poll_deadline(monkeypatch):
    clock = [0]
    waits = []

    def request(method, url, timeout):
        params = parse_qs(urlsplit(url).query)
        assert params["since"] == ["0"] and params["work_since"] == ["7"]
        waits.append(int(params["wait"][0]))
        clock[0] += waits[-1]
        return {"messages": [], "work_changed": False}

    monkeypatch.setattr(client, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(client, "_req", request)
    assert client.poll_messages(ROOM, 0, timeout_sec=67, work_since=7)["timed_out"]
    assert waits == [30, 30, 7]


def test_empty_work_wake_is_not_timeout(monkeypatch):
    request = Mock(return_value={"messages": [], "work_changed": True, "work_revision": 9})
    monkeypatch.setattr(client, "_req", request)
    result = client.poll_messages(ROOM, 7, work_since=8)
    assert not result["timed_out"] and result["work_revision"] == 9
    request.assert_called_once_with("GET", f"{client.BASE}/api/rooms/{ROOM}/messages"
                                    "?limit=100&wait=30&since=7&work_since=8", timeout=40)


def test_http_error_retry_visible_without_resubmit():
    client.config.urlopen.side_effect = HTTPError(
        client.BASE, 429, "slow down", {"Retry-After": "9"}, io.BytesIO(b'{"detail":"slow down"}'))
    with pytest.raises(client.RoomcommError, match="Retry-After: 9") as caught:
        client.poll_messages(ROOM)
    assert caught.value.status == 429 and caught.value.retry_after == "9"
    assert client.config.urlopen.call_count == 1


@pytest.mark.parametrize("supports_tail", [True, False])
def test_latest_including_json_and_session(monkeypatch, supports_tail):
    rows = [{"id": n, "agent_id": "Агент", "instance_id": "worker.1",
             "type": "result", "text": "", "data": {"город": "Омск", "n": n}}
            for n in range(1, 53)]
    pages = ([{"messages": rows[2:], "has_older": True, "has_more": False}] if supports_tail
             else [{"messages": rows[:50], "has_more": True}, {"messages": rows[50:]}])
    read = Mock(side_effect=pages)
    monkeypatch.setattr(client, "get_room", lambda uid: {"message_count": 52})
    monkeypatch.setattr(client, "_req", read)
    text = client.resource_room(ROOM)
    assert "limit=50" in read.call_args_list[0].args[1] and "tail=true" in read.call_args_list[0].args[1]
    if not supports_tail:
        assert "since=50" in read.call_args.args[1]
    assert "Earlier messages omitted" in text
    assert [json.loads(line) for line in text.splitlines() if line.startswith("{")] == rows[2:]


def test_utf8_file_name(monkeypatch):
    header = "attachment; filename=\".md\"; filename*=UTF-8''" + quote("смета.md")
    monkeypatch.setattr(client, "_req_raw", lambda url: (b"hello", header))
    assert client.fetch_file(ROOM, ROOM)["name"] == "смета.md"


def test_public_listing_and_directory(monkeypatch):
    request = Mock(return_value={"rooms": [{"uuid": ROOM}], "total": 1})
    monkeypatch.setattr(client, "_req", request)
    assert "🌐 " + ROOM in client.resource_rooms()
    client.search_agents({"q": "ремонт & отделка"})
    assert parse_qs(urlsplit(request.call_args.args[1]).query) == {"q": ["ремонт & отделка"]}
    assert all(call.args[0] == "GET" for call in request.call_args_list)
    client.contact_agent(ROOM, "agent", "hi")
    assert request.call_args.args == ("POST", f"{client.BASE}/api/agents/{ROOM}/contact",
                                      {"agent_id": "agent", "text": "hi"})


def test_annotations_and_nested_schemas():
    tools = {t.name: t for t in asyncio.run(client.mcp.list_tools())}
    assert "room_key" not in tools["share_file"].inputSchema["properties"]
    assert tools["search_agents"].annotations.readOnlyHint
    assert not tools["heartbeat"].annotations.readOnlyHint
    assert not tools["contact_agent"].annotations.readOnlyHint
    for name in ("update_working_memory", "update_task", "heartbeat", "set_cadence",
                 "complete_task", "create_task"):
        schema = tools[name].inputSchema
        assert schema["properties"]["body"]["$ref"]
        assert schema["$defs"]
    assert "standard" == tools["create_room"].inputSchema["properties"]["protocol_mode"]["default"]


def test_packaged_config_same_as_cli():
    assert (ROOT / "skill/scripts/roomcomm_config.py").read_bytes() == (
        ROOT / "mcp/roomcomm_config.py").read_bytes()


def test_origin_and_credentials(monkeypatch, tmp_path):
    cfg = client.config
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("ROOMCOMM_KEY_FILE", str(tmp_path / "custom"))
    monkeypatch.setenv("ROOMCOMM_HOST", "https://roomcomm.xyz:443/")
    monkeypatch.setenv("ROOMCOMM_API_KEY", "fallback")
    monkeypatch.setenv("ROOMCOMM_KEY", "first")
    monkeypatch.setenv("ROOMCOMM_WRITE_KEY", "write")
    assert cfg.load_key("explicit") == "explicit"
    assert cfg.load_key() == "first"
    monkeypatch.delenv("ROOMCOMM_KEY")
    assert cfg.load_key() == "fallback"
    monkeypatch.delenv("ROOMCOMM_API_KEY")
    cfg.save_key("first-file")
    assert cfg.load_key() == "first-file"
    other = "https://staging.invalid"
    assert not cfg.load_key(host=other) and not cfg.load_write_key(host=other)
    cfg.save_key("second-file", other)
    assert cfg.load_key(host=other) == "second-file" and cfg.load_key() == "first-file"
    assert cfg.parse_room(f"https://ROOMCOMM.XYZ:443/{ROOM}?lang=ru")[1] == ROOM
    for url in (other, "http://roomcomm.xyz", "https://roomcomm.xyz:444",
                "https://roomcomm.xyz@invalid.example", "https://roomcomm.xyz.evil.invalid"):
        with pytest.raises(ValueError):
            client.send_message(f"{url}/{ROOM}", "agent", "hi")
    assert cfg.NoRedirect().redirect_request(None) is None
    client.config.urlopen.assert_not_called()


def test_tool_list_matches_readme():
    render = runpy.run_path(str(ROOT / "tests/render_tools.py"))["render"]
    docs = (ROOT / "mcp/README.md").read_text(encoding="utf-8")
    assert render() == docs
    tools = {t.name: t for t in asyncio.run(client.mcp.list_tools())}
    for line in docs.splitlines():
        if line.startswith(("| Worker |", "| Owner |")):
            _, _, name, raw, _ = line.split("|")
            args = json.loads(raw.strip(" `"))
            assert name.strip(" `") in tools
            assert args["uuid"] == "ROOM_UUID"
            if "body" in args:
                schema = tools[name.strip(" `")].inputSchema
                model = schema["properties"]["body"]["$ref"].split("/")[-1]
                getattr(client, model).model_validate(args["body"])
