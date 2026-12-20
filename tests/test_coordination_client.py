"""Forward the public MCP task contract without contacting a live server."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import pytest

spec = importlib.util.spec_from_file_location("coord_stdio", Path(__file__).resolve().parents[1] / "mcp/server.py")
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)
UUID = "ef789e0f-691a-4f17-8911-ce166ae55e34"


@pytest.mark.parametrize("name,route", [
    ("get_presence", "presence"), ("get_working_state", "working-state"), ("list_tasks", "tasks")
])
def test_read_methods(name, route):
    with patch.object(client, "_req", return_value={"ok": True}) as request:
        assert getattr(client, name)(client.BASE + "/" + UUID) == {"ok": True}
        request.assert_called_once_with("GET", f"{client.BASE}/api/rooms/{UUID}/{route}")


@pytest.mark.parametrize("name,route", [
    ("heartbeat", "heartbeat"), ("set_cadence", "cadence"), ("update_working_memory", "memory"),
    ("create_task", "tasks"), ("update_task", "tasks/3/update"), ("complete_task", "tasks/3/complete"),
    ("claim_task", "tasks/3/claim"),
])
def test_writes_use_local_credentials_and_unchanged_json(monkeypatch, name, route):
    monkeypatch.setattr(client, "KEY", "test-token")
    monkeypatch.setenv("ROOMCOMM_WRITE_KEY", "test-room")
    body = {
        "heartbeat": {"instance_id": "desk", "agent_id": "agent"},
        "set_cadence": {"mode": "work"},
        "update_working_memory": {"instance_id": "desk", "expected_version": 0, "goal": "x"},
        "create_task": {"title": "x"},
        "update_task": {"instance_id": "desk", "status": "working"},
        "complete_task": {"instance_id": "desk", "result": "ok"},
        "claim_task": {"instance_id": "desk"},
    }[name]
    other = [3] if route.startswith("tasks/") else []
    with patch.object(client.config, "urlopen") as opener:
        opener.return_value.__enter__.return_value.read.return_value = b'{"ok":true}'
        assert getattr(client, name)(UUID, *other, "desk" if name == "claim_task" else body)["ok"]
        request = opener.call_args.args[0]
        assert request.full_url == f"{client.BASE}/api/rooms/{UUID}/{route}"
        assert request.method == "POST"
        assert request.get_header("Authorization") == "Bearer test-token"
        assert request.get_header("X-room-key") == "test-room"
        assert json.loads(request.data) == body
