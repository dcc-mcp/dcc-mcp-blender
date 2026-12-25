"""Regression tests for real bpy.ops operator availability detection."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from dcc_mcp_blender import _mesh_ops
from tests.conftest import load_and_call, make_mock_bpy


class _OperatorNamespace:
    """Mimic ``bpy.ops.mesh``: ``getattr`` returns a callable for any name,
    while ``dir`` enumerates only the operators registered in this Blender build.
    """

    def __init__(self, registered: set[str]):
        self._registered = registered
        self.calls: list[tuple[str, dict]] = []

    def __dir__(self):
        return sorted(set(object.__dir__(self)) | self._registered | {"calls"})

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if name in self._registered:

            def op(**kwargs):
                self.calls.append((name, kwargs))
                return {"FINISHED"}

            return op

        def missing(**kwargs):
            raise AttributeError('Calling operator "bpy.ops.mesh.{0}" error, could not be found'.format(name))

        return missing


def _fake_bpy(registered: set[str], vertices: int = 6):
    bpy = make_mock_bpy()
    mesh = SimpleNamespace(
        name="Dup",
        vertices=[object() for _ in range(vertices)],
        edges=[],
        loops=[],
        polygons=[],
        materials=[],
        uv_layers=[],
    )
    obj = SimpleNamespace(name="Dup", type="MESH", data=mesh, select_set=lambda state: None, mode="OBJECT")
    bpy.data.objects = {"Dup": obj}
    bpy.ops.mesh = _OperatorNamespace(registered)

    def mode_set(mode="OBJECT"):
        obj.mode = mode
        return {"FINISHED"}

    bpy.ops.object.mode_set.side_effect = mode_set
    return bpy


def test_merge_vertices_falls_back_when_merge_by_distance_unregistered():
    bpy = _fake_bpy({"remove_doubles", "select_all", "select_mode"})

    with patch.dict("sys.modules", {"bpy": bpy}):
        result = _mesh_ops.merge_vertices("Dup", 0.001)

    assert result["success"] is True
    assert ("remove_doubles", {"threshold": 0.001}) in bpy.ops.mesh.calls
    assert not any(name == "merge_by_distance" for name, _ in bpy.ops.mesh.calls)


def test_cleanup_mesh_uses_remove_doubles_on_blender_52():
    bpy = _fake_bpy({"remove_doubles", "select_all", "select_mode", "normals_make_consistent", "delete_loose"})

    with patch.dict("sys.modules", {"bpy": bpy}):
        result = _mesh_ops.cleanup_mesh("Dup")

    assert result["success"] is True
    assert ("remove_doubles", {"threshold": 0.0001}) in bpy.ops.mesh.calls


def test_merge_vertices_prefers_merge_by_distance_when_registered():
    bpy = _fake_bpy({"merge_by_distance", "remove_doubles", "select_all", "select_mode"})

    with patch.dict("sys.modules", {"bpy": bpy}):
        result = _mesh_ops.merge_vertices("Dup", 0.005)

    assert result["success"] is True
    assert ("merge_by_distance", {"distance": 0.005}) in bpy.ops.mesh.calls
    assert not any(name == "remove_doubles" for name, _ in bpy.ops.mesh.calls)


def test_merge_vertices_reports_unavailable_when_neither_operator_registered():
    bpy = _fake_bpy({"select_all", "select_mode"})

    with patch.dict("sys.modules", {"bpy": bpy}):
        result = _mesh_ops.merge_vertices("Dup", 0.001)

    assert result["success"] is False
    assert result["error"] == "Neither merge_by_distance nor remove_doubles is available."
    assert bpy.data.objects["Dup"].mode == "OBJECT"


def test_cleanup_mesh_reports_unavailable_and_restores_object_mode():
    bpy = _fake_bpy({"select_all", "select_mode", "normals_make_consistent", "delete_loose"})

    with patch.dict("sys.modules", {"bpy": bpy}):
        result = _mesh_ops.cleanup_mesh("Dup", fix_normals=False, delete_loose=False)

    assert result["success"] is False
    assert result["error"] == "Neither merge_by_distance nor remove_doubles is available."
    assert "operations" not in result
    assert bpy.data.objects["Dup"].mode == "OBJECT"


def test_skill_script_entrypoints_delegate_to_fixed_ops():
    bpy = _fake_bpy({"remove_doubles", "select_all", "select_mode", "normals_make_consistent", "delete_loose"})

    merged = load_and_call("blender-mesh-ops/scripts/merge_vertices.py", bpy, object_name="Dup", threshold=0.001)
    assert merged["success"] is True
    cleaned = load_and_call("blender-mesh-ops/scripts/cleanup_mesh.py", bpy, object_name="Dup")
    assert cleaned["success"] is True
    assert ("remove_doubles", {"threshold": 0.001}) in bpy.ops.mesh.calls
    assert ("remove_doubles", {"threshold": 0.0001}) in bpy.ops.mesh.calls
