"""Verify rollback receipts over MCP using native mesh and pose state."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import count
from urllib.request import Request, urlopen

import pytest

bpy = pytest.importorskip("bpy", reason="Native Blender required")
pytestmark = pytest.mark.e2e

from dcc_mcp_core.host import BlockingDispatcher  # noqa: E402

from dcc_mcp_blender import _armature_pose_ops, _face_material_ops  # noqa: E402
from dcc_mcp_blender.server import BlenderMcpServer  # noqa: E402
from tests.e2e.test_armature_pose_e2e import _pose_rig  # noqa: E402
from tests.e2e.test_face_materials_e2e import _fixture  # noqa: E402


@contextmanager
def _mcp_client(tmp_path, skill):
    dispatcher = BlockingDispatcher()
    server = BlenderMcpServer(
        port=0,
        gateway_port=0,
        enable_gateway_failover=False,
        dispatcher=dispatcher,
        registry_dir=str(tmp_path),
    )
    server.start(install_atexit_hook=False)
    try:
        server.discover_skills()
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        ids = count(1)

        def post(method, params, notification=False):
            body = {"jsonrpc": "2.0", "method": method, "params": params}
            if not notification:
                body["id"] = next(ids)
            request = Request(server.mcp_url, data=json.dumps(body).encode(), headers=headers)
            with urlopen(request, timeout=15) as response:
                session_id = response.headers.get("Mcp-Session-Id")
                if session_id:
                    headers["Mcp-Session-Id"] = session_id
                raw = response.read()
                if not raw:
                    return None
                reply = json.loads(raw)
                assert "error" not in reply, reply
                assert reply["id"] == body["id"], reply
                return reply["result"]

        with ThreadPoolExecutor(max_workers=1) as client:

            def rpc(method, params, notification=False):
                pending = client.submit(post, method, params, notification)
                while not pending.done():
                    dispatcher.tick(16)
                    time.sleep(0.005)
                return pending.result()

            initialized = rpc(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "rollback-contract-test", "version": "1"},
                },
            )
            headers["MCP-Protocol-Version"] = initialized["protocolVersion"]
            rpc("notifications/initialized", {}, notification=True)

            def call(name, arguments):
                result = rpc("tools/call", {"name": name, "arguments": arguments})
                payload = result.get("structuredContent")
                if payload is None:
                    payload = json.loads(result["content"][0]["text"])
                return result, payload

            result = rpc("tools/call", {"name": "load_skill", "arguments": {"skill_name": skill}})
            assert not result.get("isError"), result
            yield call
    finally:
        server.stop()


@pytest.fixture
def face_session(tmp_path):
    obj = _fixture()
    with _mcp_client(tmp_path, "blender-materials") as call:
        yield obj, call


@pytest.fixture
def pose_session(tmp_path):
    rig = _pose_rig()
    with _mcp_client(tmp_path, "blender-rigging") as call:
        yield rig, call


@pytest.mark.parametrize("expected", ["restored", "residual", "indeterminate"])
def test_face_material_rollback_over_mcp(face_session, monkeypatch, expected):
    obj, mcp_call = face_session
    target = {"object_name": obj.name}
    _, inspected = mcp_call("blender_materials__inspect_face_materials", target)
    revision = inspected["context"]["revision"]
    original_revision = _face_material_ops._revision
    slots_before = len(obj.material_slots)
    failed = False

    def revision_with_fault(target):
        nonlocal failed
        if not failed and target.data.polygons[0].material_index == 1:
            failed = True
            if expected == "residual":
                target.data.materials.append(bpy.data.materials.new("ResidualSlot"))
            raise RuntimeError("Injected failure after polygon assignment")
        if failed and expected == "indeterminate":
            raise RuntimeError("Slot revision readback unavailable")
        return original_revision(target)

    with monkeypatch.context() as fault:
        fault.setattr(_face_material_ops, "_revision", revision_with_fault)
        result, payload = mcp_call(
            "blender_materials__assign_face_materials",
            {**target, "expected_revision": revision, "assignments": [{"face_index": 0, "material_index": 1}]},
        )
    assert failed and result.get("isError"), result
    assert payload["success"] is False
    assert payload["context"]["error_code"] == "face_material_assignment_failed"
    assert payload["_meta"]["dcc.error"]["message"] == "Injected failure after polygon assignment"
    assert payload["context"]["rollback_outcome"] == expected, payload
    assert payload["context"]["rollback_verified"] is (expected == "restored")
    assert obj.data.polygons[0].material_index == 0
    assert len(obj.material_slots) == slots_before + int(expected == "residual")
    _, after = mcp_call("blender_materials__inspect_face_materials", target)
    assert after["success"]
    assert after["context"]["assignments"] == inspected["context"]["assignments"]
    assert (after["context"]["revision"] == revision) is (expected != "residual")


@pytest.mark.parametrize("expected", ["restored", "residual", "indeterminate"])
def test_pose_rollback_over_mcp(pose_session, monkeypatch, expected):
    rig, mcp_call = pose_session
    target = {"armature_name": rig.name, "bone_names": ["root"]}
    _, inspected = mcp_call("blender_rigging__inspect_armature", target)
    bone = rig.pose.bones["root"]
    before = tuple(bone.location)
    original_evaluate = _armature_pose_ops._evaluated_bones
    original_apply = _armature_pose_ops._apply_channels
    failed = False

    def evaluate_with_fault(host, armature):
        nonlocal failed
        if not failed:
            assert bone.location.x == 1
            failed = True
            raise RuntimeError("Injected failure after pose assignment")
        if expected != "restored":
            raise RuntimeError("Evaluated pose readback unavailable")
        return original_evaluate(host, armature)

    def apply_with_fault(target_bone, values):
        if failed and expected == "residual":
            raise RuntimeError("Pose restoration setter unavailable")
        original_apply(target_bone, values)

    with monkeypatch.context() as fault:
        fault.setattr(_armature_pose_ops, "_apply_channels", apply_with_fault)
        fault.setattr(_armature_pose_ops, "_evaluated_bones", evaluate_with_fault)
        result, payload = mcp_call(
            "blender_rigging__set_pose_bone_transforms",
            {"armature_name": rig.name, "transforms": [{"bone_name": "root", "location": [1, 0, 0]}]},
        )
    assert failed and result.get("isError"), result
    assert payload["success"] is False
    assert payload["context"]["rollback_outcome"] == expected, payload
    assert payload["context"]["rolled_back"] is (expected == "restored")
    assert "Injected failure after pose assignment" in payload["error"]
    assert tuple(bone.location) == ((1, 0, 0) if expected == "residual" else before)
    _, after = mcp_call("blender_rigging__inspect_armature", target)
    assert after["success"]
    assert (after["context"]["bones"] == inspected["context"]["bones"]) is (expected != "residual")
