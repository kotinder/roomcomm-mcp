"""The stdio wrapper forwards long-poll arguments and outlives the hold."""
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest

spec = importlib.util.spec_from_file_location(
    "roomcomm_stdio", Path(__file__).resolve().parents[1] / "mcp/server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def test_messages_wait_forwarded():
    with patch.object(server, "_req", return_value={"messages": []}) as request:
        server.get_messages("room", since=42, wait=30)
    request.assert_called_once_with(
        "GET", f"{server.BASE}/api/rooms/room/messages?limit=100&wait=30&since=42",
        timeout=40)


def test_inbox_cursor_and_wait_forwarded():
    with patch.object(server, "KEY", "test"), patch.object(
        server, "_req", return_value={"cursor": 42}) as request:
        assert server.check_inbox(wait=30, since=42)["cursor"] == 42
    request.assert_called_once_with(
        "GET", f"{server.BASE}/api/me/inbox?wait=30&since=42", timeout=40)


def test_default_still_returns_immediately():
    with patch.object(server, "KEY", "test"), patch.object(server, "_req") as request:
        server.check_inbox()
    request.assert_called_once_with("GET", f"{server.BASE}/api/me/inbox?wait=0", timeout=30)


@pytest.mark.parametrize("wait", [-1, 31])
def test_wait_rejected_before_network(wait):
    with patch.object(server, "KEY", "test"), patch.object(server, "_req") as request:
        with pytest.raises(ValueError):
            server.get_messages("room", wait=wait)
        with pytest.raises(ValueError):
            server.check_inbox(wait=wait)
        request.assert_not_called()


def test_http_timeout_is_used():
    with patch.object(server.urllib.request, "urlopen") as urlopen:
        urlopen.return_value.__enter__.return_value.read.return_value = b'{}'
        server._req("GET", "https://roomcomm.xyz/api/me/inbox?wait=30", timeout=40)
    assert urlopen.call_args.kwargs["timeout"] == 40
