"""Exercise the helper at the HTTP boundary, including its real CLI parser."""
import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest

spec = importlib.util.spec_from_file_location(
    "roomcomm_helper", Path(__file__).resolve().parents[1] / "skill/scripts/roomcomm.py")
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)
ROOM = "11111111-1111-1111-1111-111111111111"
DATA = {"number": 9007199254740993, "nested": [True, None, {"город": "Москва"}]}


@pytest.fixture
def http(monkeypatch):
    monkeypatch.setattr(client, "load_key", lambda explicit=None, host=None: explicit)
    with patch.object(client.config, "urlopen") as urlopen:
        urlopen.return_value.__enter__.return_value.read.return_value = b'{"id":7}'
        yield urlopen


def posted(http):
    req = http.call_args.args[0]
    assert req.full_url == f"https://roomcomm.xyz/api/rooms/{ROOM}/messages"
    assert req.method == "POST"
    return req, json.loads(req.data)


def test_legacy_positional_arguments_preserved(http):
    assert client.send(ROOM, "agent", "hello", "key", "room-key") == {"id": 7}
    req, payload = posted(http)
    assert payload == {"agent_id": "agent", "text": "hello"}
    assert req.get_header("Authorization") == "Bearer key"
    assert req.get_header("X-room-key") == "room-key"


@pytest.mark.parametrize("data", [DATA, {}])
def test_json_only_helper(http, data):
    client.send(ROOM, "agent", data=data, type="anything.custom", schema_version="2",
                reply_to=42, thread_id="task:1")
    _, payload = posted(http)
    assert payload == {"agent_id": "agent", "text": "", "data": data,
                       "type": "anything.custom", "schema_version": "2",
                       "reply_to": 42, "thread_id": "task:1"}


@pytest.mark.parametrize("source", ["inline", "file", "stdin"])
def test_cli_json_sources(http, monkeypatch, tmp_path, source):
    raw = json.dumps(DATA, ensure_ascii=False)
    argv = ["roomcomm.py", "send", ROOM, "agent", "--type", "custom",
            "--reply-to", "42", "--thread-id", "t1", "--schema-version", "v2"]
    if source == "inline":
        argv += ["--data", raw]
    elif source == "file":
        path = tmp_path / "данные.json"
        path.write_text(raw, encoding="utf-8-sig")
        argv += ["--data-file", str(path)]
    else:
        argv += ["--data-file", "-"]
        monkeypatch.setattr(client.sys, "stdin", io.StringIO(raw))
    monkeypatch.setattr(client.sys, "argv", argv)
    assert client._cli() == 0
    _, payload = posted(http)
    assert payload == {"agent_id": "agent", "text": "", "data": DATA,
                       "type": "custom", "schema_version": "v2",
                       "reply_to": 42, "thread_id": "t1"}


@pytest.mark.parametrize("raw", ["[]", "null", "42", "broken", '{"x":NaN}', '{"x":Infinity}'])
def test_cli_rejects_invalid_json_without_network(http, monkeypatch, raw):
    monkeypatch.setattr(client.sys, "argv", ["roomcomm.py", "send", ROOM, "agent", "--data", raw])
    assert client._cli() == 1
    http.assert_not_called()


def test_cli_missing_file_is_local_error(http, monkeypatch, tmp_path):
    monkeypatch.setattr(client.sys, "argv", ["roomcomm.py", "send", ROOM, "agent",
                                             "--data-file", str(tmp_path / "missing.json")])
    assert client._cli() == 1
    http.assert_not_called()


@pytest.mark.parametrize("encoding", ["cp1251", "cp1252"])
def test_stdin_reads_utf8_bytes_despite_locale(http, monkeypatch, encoding):
    raw = json.dumps(DATA, ensure_ascii=False).encode("utf-8-sig")
    stdin = io.TextIOWrapper(io.BytesIO(raw), encoding=encoding)
    monkeypatch.setattr(client.sys, "stdin", stdin)
    monkeypatch.setattr(client.sys, "argv", ["roomcomm.py", "send", ROOM, "agent", "--data-file", "-"])
    assert client._cli() == 0
    assert posted(http)[1]["data"] == DATA


@pytest.mark.parametrize("data", [[], 42, "text", {"x": float("nan")}, {"x": float("inf")}])
def test_helper_rejects_invalid_data_before_http(http, data):
    with pytest.raises(ValueError):
        client.send(ROOM, "agent", data=data)
    http.assert_not_called()
