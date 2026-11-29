"""Verify the fixed-seed Geometry Nodes recipe in a native Blender process."""

from __future__ import annotations

from functools import partial

import pytest

bpy = pytest.importorskip("bpy", reason="Native Blender required")
pytestmark = pytest.mark.e2e

from tests.e2e.conftest import load_skill  # noqa: E402

SURFACE_VERTICES = ((-4, -4, 0), (4, -4, 0), (4, 4, 0), (-4, 4, 0))
SURFACE_FACE = (0, 1, 2, 3)


def _call(skill, tool, **arguments):
    result = load_skill(skill, tool).main(**arguments)
    assert result["success"], result
    return result["context"]


def _scatter_positions(object_name):
    bpy.context.view_layer.update()
    obj = bpy.data.objects[object_name]
    assert tuple(tuple(vertex.co) for vertex in obj.data.vertices) == SURFACE_VERTICES
    assert tuple(tuple(face.vertices) for face in obj.data.polygons) == (SURFACE_FACE,)
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        assert mesh is not None
        assert len(mesh.edges) == len(mesh.polygons) == 0
        positions = sorted(tuple(vertex.co) for vertex in mesh.vertices)
    finally:
        evaluated.to_mesh_clear()

    assert positions
    assert all(-4.000001 <= x <= 4.000001 and -4.000001 <= y <= 4.000001 and abs(z) < 1e-6 for x, y, z in positions)
    return positions


def test_seeded_surface_scatter_survives_save_and_reopen(tmp_path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    object_name = "ScatterSurface"
    _call(
        "blender-data-geometry",
        "create_mesh_from_data",
        name=object_name,
        vertices=[list(vertex) for vertex in SURFACE_VERTICES],
        faces=[list(SURFACE_FACE)],
    )
    geometry = partial(_call, "blender-geometry-nodes")
    graph = partial(_call, "blender-shader-nodes")
    group_name = geometry("create_geometry_node_group", name="Seeded Scatter", template="pass_through")["group_name"]
    interface = geometry("inspect_geometry_node_interface", group_name=group_name)
    identifiers = {}
    for label, socket_type in (("Density", "NodeSocketFloat"), ("Seed", "NodeSocketInt")):
        interface = geometry(
            "create_geometry_node_socket",
            group_name=group_name,
            name=label,
            socket_type=socket_type,
            in_out="INPUT",
            expected_revision=interface["revision"],
        )
        identifiers[label] = interface["socket"]["identifier"]

    tree = {"kind": "geometry", "group_name": group_name}
    graph("create_node", node_tree_ref=tree, name="Distribute", node_type="GeometryNodeDistributePointsOnFaces")
    graph("create_node", node_tree_ref=tree, name="Points to Vertices", node_type="GeometryNodePointsToVertices")
    for from_node, from_socket, to_node, to_socket in (
        ("Group Input", "Geometry", "Distribute", "Mesh"),
        ("Group Input", "Density", "Distribute", "Density"),
        ("Group Input", "Seed", "Distribute", "Seed"),
        ("Distribute", "Points", "Points to Vertices", "Points"),
        ("Points to Vertices", "Mesh", "Group Output", "Geometry"),
    ):
        graph(
            "connect_nodes",
            node_tree_ref=tree,
            from_node=from_node,
            from_socket=from_socket,
            to_node=to_node,
            to_socket=to_socket,
        )

    target = {"object_name": object_name, "modifier_name": "Scatter"}
    geometry("assign_geometry_node_group", group_name=group_name, **target)
    set_input = partial(geometry, "set_geometry_node_modifier_input", **target)

    def read_inputs(density, seed):
        info = geometry("evaluate_geometry_nodes_info", **target)
        assert info["group_name"] == group_name
        inputs = {item["identifier"]: item["value"] for item in info["inputs"] if item["in_out"] == "INPUT"}
        assert inputs[identifiers["Density"]] == density
        assert inputs[identifiers["Seed"]] == seed
        assert type(inputs[identifiers["Seed"]]) is int

    set_input(input_name=identifiers["Density"], value=2.0)
    set_input(input_name=identifiers["Seed"], value=37)
    read_inputs(density=2.0, seed=37)
    baseline = _scatter_positions(object_name)

    set_input(input_name=identifiers["Seed"], value=71)
    read_inputs(density=2.0, seed=71)
    assert set(_scatter_positions(object_name)) - set(baseline)
    set_input(input_name=identifiers["Seed"], value=37)
    read_inputs(density=2.0, seed=37)
    assert _scatter_positions(object_name) == baseline

    set_input(input_name=identifiers["Density"], value=12.0)
    read_inputs(density=12.0, seed=37)
    dense = _scatter_positions(object_name)
    assert len(dense) > len(baseline)

    filepath = str(tmp_path / "seeded-scatter.blend")
    _call("blender-scene", "save_scene", filepath=filepath)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert object_name not in bpy.data.objects
    _call("blender-scene", "open_scene", filepath=filepath)
    read_inputs(density=12.0, seed=37)
    assert _scatter_positions(object_name) == dense
