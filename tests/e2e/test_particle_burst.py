"""Check evaluated particle geometry in a native Blender process."""

import math

import pytest

from tests.e2e.conftest import load_skill

bpy = pytest.importorskip("bpy")
pytestmark = pytest.mark.e2e


def test_particle_birth_motion_decay_and_replay(tmp_path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    mesh = bpy.data.meshes.new("Point")
    mesh.from_pydata([(0, 0, 0)], [], [])
    emitter = bpy.data.objects.new("Emitter", mesh)
    scene.collection.objects.link(emitter)
    skill = "blender-geometry-nodes"
    create = load_skill(skill, "create_particle_burst_group").main
    assign = load_skill(skill, "assign_geometry_node_group").main
    configure = load_skill(skill, "set_geometry_node_modifier_input").main
    result = create(name="Burst")
    assert result["success"], result
    assert not create(name="Burst")["success"]
    result = assign(object_name=emitter.name, group_name="Burst", modifier_name="Particles")
    assert result["success"], result

    def set_input(name, value):
        result = configure(object_name=emitter.name, modifier_name="Particles", input_name=name, value=value)
        assert result["success"], result

    set_input("Count", 3)
    set_input("Start Seconds", 1.0)
    for name in ("Velocity Min", "Velocity Max"):
        set_input(name, [2.0, 0.0, 0.0])
    set_input("Acceleration", [0.0, 0.0, -2.0])
    group = bpy.data.node_groups["Burst"]
    output = next(node for node in group.nodes if node.type == "GROUP_OUTPUT")
    instances = output.inputs["Geometry"].links[0].from_socket
    realize = group.nodes.new("GeometryNodeRealizeInstances")
    group.links.new(instances, realize.inputs["Geometry"])
    group.links.new(realize.outputs["Geometry"], output.inputs["Geometry"])

    def positions(frame):
        scene.frame_set(frame)
        obj = emitter.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return [tuple(obj.matrix_world @ vert.co) for vert in obj.data.vertices]

    assert positions(23) == []
    assert len(positions(24)) == 3
    halfway = positions(36)
    assert len(halfway) == 3
    for point in halfway:
        assert point == pytest.approx((1, 0, -0.25))
    assert positions(48) == []
    assert len(positions(36)) == 3
    emitter.rotation_euler.z = math.pi / 2
    for point in positions(36):
        assert point == pytest.approx((0, 1, -0.25), abs=1e-6)

    set_input("Count", 32)
    set_input("Emission Seconds", 0.5)
    set_input("Velocity Max", [4.0, 1.0, 0.0])
    middle = positions(30)
    assert 0 < len(middle) < 32
    assert len(positions(36)) == 32
    assert positions(30) == middle
    for angle in (0, 1):
        camera = bpy.data.objects.new("View", bpy.data.cameras.new("View"))
        scene.collection.objects.link(camera)
        camera.rotation_euler.z = angle
        scene.camera = camera
        assert positions(30) == middle
    set_input("Seed", 1)
    assert positions(30) != middle
    set_input("Seed", 0)
    archive = str(tmp_path / "burst.blend")
    bpy.ops.wm.save_as_mainfile(filepath=archive)
    bpy.ops.wm.open_mainfile(filepath=archive, load_ui=False)
    scene, emitter = bpy.context.scene, bpy.data.objects["Emitter"]
    assert positions(30) == middle


def test_legacy_emitter_reports_evaluated_parent_positions():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(location=(10, 4, -3))
    obj = bpy.context.active_object
    bpy.ops.object.particle_system_add()
    system = obj.particle_systems[0]
    settings = system.settings
    settings.count = 8
    settings.frame_start = 2
    settings.frame_end = 2
    settings.lifetime = 3
    settings.physics_type = "NO"
    settings.emit_from = "VERT"
    inspect = load_skill("blender-physics", "inspect_particle_emission").main

    def snapshot(frame):
        bpy.context.scene.frame_set(frame)
        result = inspect(object_name=obj.name, system_name=system.name)
        assert result["success"], result
        assert result["context"]["frame"] == frame
        return result["context"]

    assert snapshot(1)["bounds_world"] is None
    snapshot(2)
    active = snapshot(3)
    assert active["alive_parent_count"] == active["allocated_parent_count"] == 8
    for corner in active["bounds_world"].values():
        assert all(abs(value - center) <= 1.001 for value, center in zip(corner, obj.location))
    snapshot(4)
    assert snapshot(5)["alive_parent_count"] == 0
    settings.type = "HAIR"
    assert not inspect(object_name=obj.name)["success"]

    settings.type = "EMITTER"
    other = bpy.data.scenes.new("Other scene")
    other.collection.objects.link(obj)
    for collection in list(obj.users_collection):
        if collection != other.collection:
            collection.objects.unlink(obj)
    bpy.context.view_layer.update()
    hidden = inspect(object_name=obj.name)
    assert not hidden["success"]
    assert "dependency graph" in hidden["message"]
