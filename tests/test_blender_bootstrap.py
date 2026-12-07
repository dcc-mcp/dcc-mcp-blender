"""Regression tests for retiring add-on UI servers before headless Blender serving."""

from __future__ import annotations

import pytest

from dcc_mcp_blender import blender_bootstrap


def _install_fakes(monkeypatch, events, dispatcher):
    class FakeServer:
        mcp_url = "http://127.0.0.1:59001/mcp"

        def __init__(self, **kwargs):
            assert kwargs["dispatcher"] is dispatcher
            events.append(("server_init", kwargs.get("port")))

        def start(self):
            events.append("server_start")

        def discover_skills(self):
            events.append("discover_skills")

        def stop(self):
            events.append("server_stop")

    class FakeHost:
        def __init__(self, value):
            assert value is dispatcher

        def run_headless(self):
            events.append("run_headless")

    monkeypatch.setenv("DCC_MCP_BLENDER_INSTANCE_TYPE", "standalone")
    monkeypatch.delenv("DCC_MCP_BLENDER_INSTANCE_TYPE", raising=False)
    monkeypatch.setattr(blender_bootstrap, "BlockingDispatcher", lambda: dispatcher)
    monkeypatch.setattr(blender_bootstrap, "BlenderMcpServer", FakeServer)
    monkeypatch.setattr(blender_bootstrap, "BlenderHost", FakeHost)


def test_blender_bootstrap_stops_preexisting_addon_server_before_starting_headless(monkeypatch):
    events = []
    dispatcher = object()

    _install_fakes(monkeypatch, events, dispatcher)
    monkeypatch.setattr(blender_bootstrap, "stop_server", lambda: events.append("stop_addon_server"))

    blender_bootstrap.main(port=0)

    assert events == [
        "stop_addon_server",
        ("server_init", 0),
        "server_start",
        "discover_skills",
        "run_headless",
        "server_stop",
    ]


def test_blender_bootstrap_retries_failed_cleanup_even_when_get_server_hides_it(monkeypatch):
    """A retained failed cleanup is hidden by get_server(); stop_server must still be retried."""
    events = []
    dispatcher = object()

    def retry_cleanup():
        events.append("retry_stop")

    _install_fakes(monkeypatch, events, dispatcher)
    # Reintroducing a `get_server() is not None` gate would skip retirement here.
    monkeypatch.setattr(blender_bootstrap, "get_server", lambda: None, raising=False)
    monkeypatch.setattr(blender_bootstrap, "stop_server", retry_cleanup)

    blender_bootstrap.main(port=0)

    assert events[0] == "retry_stop"
    assert ("server_init", 0) in events


def test_blender_bootstrap_aborts_startup_when_retirement_fails(monkeypatch):
    events = []
    dispatcher = object()

    def failing_stop():
        events.append("stop_failed")
        raise RuntimeError("native cleanup failed")

    _install_fakes(monkeypatch, events, dispatcher)
    monkeypatch.setattr(blender_bootstrap, "stop_server", failing_stop)

    with pytest.raises(RuntimeError, match="failed to retire the existing server"):
        blender_bootstrap.main(port=0)

    assert events == ["stop_failed"]
