"""Read back native edge intent and OBJ shading on a hard-surface hinge."""

from __future__ import annotations

import pytest

bpy = pytest.importorskip("bpy", reason="Native Blender required")
pytestmark = pytest.mark.e2e

from tests.e2e.conftest import load_skill  # noqa: E402

OBJECT_NAME = "EdgeIntentHinge"
EDGE_VALUES = {"sharp": True, "seam": True, "crease": 0.4, "bevel_weight": 0.75}


def _call(skill, tool, **arguments):
    result = load_skill(skill, tool).main(**arguments)
    assert result["success"], result
    return result["context"]


def _edge_target():
    page = _call("blender-mesh-ops", "inspect_mesh_components", object_name=OBJECT_NAME, component="edge")
    hinge = next(item["index"] for item in page["records"] if set(item["vertex_indices"]) == {0, 1})
    return {"object_name": OBJECT_NAME, "edge_indices": [hinge], "expected_revision": page["revision"]}


@pytest.fixture
def hinge():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _call(
        "blender-data-geometry",
        "create_mesh_from_data",
        name=OBJECT_NAME,
        vertices=[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1]],
        faces=[[0, 1, 2, 3], [1, 0, 4, 5]],
    )
    obj = bpy.data.objects[OBJECT_NAME]
    mesh = obj.data
    # Fixture data only. The edge attributes under test are set by the tool.
    mesh.materials.append(bpy.data.materials.new("HingeFront"))
    mesh.materials.append(bpy.data.materials.new("HingeBack"))
    for face in mesh.polygons:
        face.use_smooth = True
        face.material_index = face.index
    uvs = mesh.uv_layers.new(name="HingeUV")
    for loop, uv in zip(uvs.uv, ((0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5), (0.75, 0), (0.5, 0), (0.5, 0.5), (0.75, 0.5))):
        loop.vector = uv
    mesh.update()
    return obj


def test_edge_intent_patch_and_native_reopen(hinge, tmp_path):
    target = _edge_target()
    edge_index = target["edge_indices"][0]
    mesh = hinge.data
    updated = _call("blender-mesh-ops", "set_mesh_edge_intent", **target, intent=EDGE_VALUES)
    assert updated["mutation_applied"] is True
    record = updated["records"][0]
    assert record["edge_index"] == edge_index
    assert set(record["vertex_indices"]) == {0, 1}
    assert record["sharp"] is record["seam"] is True
    assert record["crease"] == pytest.approx(0.4)
    assert record["bevel_weight"] == 0.75
    assert [edge.index for edge in mesh.edges if edge.use_edge_sharp] == [edge_index]
    assert [edge.index for edge in mesh.edges if edge.use_seam] == [edge_index]
    assert mesh.attributes["crease_edge"].data[edge_index].value == record["crease"]
    assert mesh.attributes["bevel_weight_edge"].data[edge_index].value == record["bevel_weight"]
    assert _call("blender-mesh-ops", "inspect_mesh_edge_intent", **target)["records"] == [record]
    noop = _call("blender-mesh-ops", "set_mesh_edge_intent", **target, intent=EDGE_VALUES)
    assert noop["mutation_applied"] is False
    cleared = _call("blender-mesh-ops", "set_mesh_edge_intent", **target, intent={"seam": False, "bevel_weight": 0})
    assert cleared["records"] == [dict(record, seam=False, bevel_weight=0.0)]
    _call("blender-mesh-ops", "set_mesh_edge_intent", **target, intent={"seam": True, "bevel_weight": 0.75})

    filepath = str(tmp_path / "hinge.blend")
    _call("blender-scene", "save_scene", filepath=filepath)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert OBJECT_NAME not in bpy.data.objects
    _call("blender-scene", "open_scene", filepath=filepath)
    assert _call("blender-mesh-ops", "inspect_mesh_edge_intent", **_edge_target())["records"] == [record]


def _position(obj, vertex_index):
    return tuple(round(value, 6) for value in obj.matrix_world @ obj.data.vertices[vertex_index].co)


def _edge_endpoints(obj):
    return {tuple(sorted(_position(obj, index) for index in edge.vertices)) for edge in obj.data.edges}


def _corners(obj):
    mesh = obj.data
    normal_matrix = obj.matrix_world.to_3x3().inverted().transposed()
    uv = mesh.uv_layers.active.uv
    records = {}
    for face in mesh.polygons:
        corners = {}
        for loop_index in face.loop_indices:
            point = _position(obj, mesh.loops[loop_index].vertex_index)
            normal = (normal_matrix @ mesh.corner_normals[loop_index].vector).normalized()
            corners[point] = (tuple(uv[loop_index].vector), tuple(normal))
        records[tuple(sorted(corners))] = (mesh.materials[face.material_index].name, corners)
    return records


def _hinge_normals(records):
    return [corners[(0.0, 0.0, 0.0)][1] for _, corners in records.values()]


def test_obj_reimport_preserves_sharp_shading_uvs_and_materials(hinge, tmp_path):
    first, second = _hinge_normals(_corners(hinge))
    assert first == pytest.approx(second)
    target = _edge_target()
    _call("blender-mesh-ops", "set_mesh_edge_intent", **target, intent=EDGE_VALUES)
    _call("blender-mesh-ops", "set_mesh_edge_intent", **target, intent={"sharp": False})
    first, second = _hinge_normals(_corners(hinge))
    assert first == pytest.approx(second)
    _call("blender-mesh-ops", "set_mesh_edge_intent", **target, intent={"sharp": True})
    expected = _corners(hinge)
    expected_edges = _edge_endpoints(hinge)
    assert {tuple(round(value, 5) for value in normal) for normal in _hinge_normals(expected)} == {
        (0.0, 0.0, 1.0),
        (0.0, 1.0, 0.0),
    }

    path = str(tmp_path / "hinge.obj")
    _call(
        "blender-geometry",
        "export_obj",
        path=path,
        object_names=[OBJECT_NAME],
        options={"export_normals": True, "export_uv": True, "export_materials": True, "export_smooth_groups": True},
    )
    bpy.ops.wm.read_factory_settings(use_empty=True)
    imported = _call("blender-interchange", "import_obj", path=path)
    (name,) = imported["imported_object_names"]
    obj = bpy.data.objects[name]
    assert (len(obj.data.vertices), len(obj.data.edges), len(obj.data.polygons)) == (6, 7, 2)
    assert _edge_endpoints(obj) == expected_edges
    actual = _corners(obj)
    assert actual.keys() == expected.keys()
    for face, (expected_material, expected_corners) in expected.items():
        material, corners = actual[face]
        assert material == expected_material
        for point, (uv, normal) in expected_corners.items():
            assert corners[point][0] == pytest.approx(uv, abs=1e-6)
            assert corners[point][1] == pytest.approx(normal, abs=1e-5)
