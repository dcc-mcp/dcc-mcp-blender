"""Regression tests for retiring add-on UI servers before headless Blender serving."""

from __future__ import annotations

from dcc_mcp_blender import blender_bootstrap


def test_blender_bootstrap_stops_preexisting_addon_server_before_starting_headless(monkeypatch):
    events = []
    dispatcher = object()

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
    monkeypatch.setattr(blender_bootstrap, "get_server", lambda: object())
    monkeypatch.setattr(blender_bootstrap, "stop_server", lambda: events.append("stop_addon_server"))
    monkeypatch.setattr(blender_bootstrap, "BlockingDispatcher", lambda: dispatcher)
    monkeypatch.setattr(blender_bootstrap, "BlenderMcpServer", FakeServer)
    monkeypatch.setattr(blender_bootstrap, "BlenderHost", FakeHost)

    blender_bootstrap.main(port=0)

    assert events == [
        "stop_addon_server",
        ("server_init", 0),
        "server_start",
        "discover_skills",
        "run_headless",
        "server_stop",
    ]
