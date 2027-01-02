"""Verify typed pose keys, assigned-slot isolation and rendered frame readback."""

from __future__ import annotations

import math
import time
from pathlib import Path

import pytest

bpy = pytest.importorskip("bpy", reason="Native Blender required")
pytestmark = pytest.mark.e2e

from dcc_mcp_blender import _render_job_ops  # noqa: E402
from dcc_mcp_blender._animation_ops import action_fcurves  # noqa: E402
from tests.e2e.conftest import load_skill  # noqa: E402

BONE = 'Control "X"'
RESOLUTION = 32


def _call(skill, tool, **arguments):
    result = load_skill(skill, tool).main(**arguments)
    assert result["success"], result
    return result["context"]


def _rig(name):
    _call("blender-rigging", "create_armature", name=name, location=[0, 0, 0])
    _call("blender-rigging", "create_bone", armature_name=name, bone_name=BONE, head=[0, 0, 0], tail=[0, 1, 0])
    return bpy.data.objects[name]


def _pose_key(armature, frame, x, **options):
    _call(
        "blender-rigging",
        "set_pose_bone_transforms",
        armature_name=armature.name,
        transforms=[{"bone_name": BONE, "location": [x, 0, 0]}],
    )
    key = _call(
        "blender-animation",
        "set_pose_bone_keyframe",
        armature_name=armature.name,
        bone_name=BONE,
        channel="location",
        index=0,
        frame=frame,
        **options,
    )
    assert key["value"] == x
    assert key["frame"] == frame
    return key


def _pose_x(armature, frame):
    info = _call(
        "blender-rigging", "inspect_armature", armature_name=armature.name, bone_names=[BONE], include_constraints=False
    )
    assert info["frame"] == frame
    return info["bones"][0]["pose"]["matrix_armature_space"][0][3]


def test_pose_keyframe_writes_only_assigned_action_slot():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    first = _rig("FirstRig")
    second = _rig("SecondRig")
    _call("blender-animation", "set_current_frame", frame=7)
    left = _pose_key(first, 1, -1.0)
    shared = first.animation_data.action
    second.animation_data_create()
    second.animation_data.action = shared
    second.animation_data.action_slot = shared.slots.new(id_type="OBJECT", name=second.name)
    right = _pose_key(second, 1, 1.0)
    assert left["action_name"] == right["action_name"] == shared.name
    assert left["data_path"] == right["data_path"] == first.pose.bones[BONE].path_from_id("location")
    assert left["action_slot_handle"] != right["action_slot_handle"]
    assert left["frame_current"] == right["frame_current"] == 7
    assert _pose_key(first, 1, -1.0)["mutation_applied"] is False
    updated = _pose_key(first, 1, -2.0)
    assert updated["mutation_applied"] is True
    assert updated["action_slot_handle"] == left["action_slot_handle"]
    _call("blender-animation", "set_current_frame", frame=1)
    assert _pose_x(first, 1) == pytest.approx(-2)
    assert _pose_x(second, 1) == pytest.approx(1)


def test_pose_keyframe_rejects_an_integer_frame_near_an_existing_subframe():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    armature = _rig("SubframeRig")
    bone = armature.pose.bones[BONE]
    path = bone.path_from_id("location")
    bone.location.x = 1
    assert armature.keyframe_insert(data_path=path, index=0, frame=24.005)
    bone.location.x = 2
    key_tool = load_skill("blender-animation", "set_pose_bone_keyframe")
    result = key_tool.main(armature_name=armature.name, bone_name=BONE, channel="location", index=0, frame=24)
    assert not result["success"]
    assert result["context"]["mutation_applied"] is False
    ((_, curve),) = action_fcurves(armature)
    (point,) = curve.keyframe_points
    assert tuple(point.co) == pytest.approx((24.005, 1.0))


@pytest.mark.parametrize(("strip_influence", "action_influence"), [(0.5, 1.0), (1.0, 0.5)])
def test_pose_keyframe_rejects_remapping_nla_without_writing(strip_influence, action_influence):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    armature = _rig("NLAProtectedRig")
    _pose_key(armature, 1, 0.0)
    track = armature.animation_data.nla_tracks.new()
    strip = track.strips.new("Lower", 1, armature.animation_data.action)
    strip.blend_type = "REPLACE"
    strip.influence = strip_influence
    armature.animation_data.action_influence = action_influence
    bone = armature.pose.bones[BONE]
    bone.location.x = 1.25
    before = [
        (curve["data_path"], curve["array_index"], curve["frames"])
        for curve in _call("blender-animation", "get_keyframes", object_name=armature.name)["fcurves"]
    ]
    key_tool = load_skill("blender-animation", "set_pose_bone_keyframe")
    result = key_tool.main(armature_name=armature.name, bone_name=BONE, channel="location", index=0, frame=3)
    assert not result["success"]
    assert result["context"]["mutation_applied"] is False
    assert [
        (curve["data_path"], curve["array_index"], curve["frames"])
        for curve in _call("blender-animation", "get_keyframes", object_name=armature.name)["fcurves"]
    ] == before


@pytest.mark.parametrize("strip_influence, action_influence", [(0.5, 1.0), (1.0, 0.5)])
def test_pose_keyframe_rejects_quaternion_write_mask_expansion(strip_influence, action_influence):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    armature = _rig("QuaternionGuardRig")
    bone = armature.pose.bones[BONE]
    bone.rotation_mode = "QUATERNION"
    path = bone.path_from_id("rotation_quaternion")
    bone.rotation_quaternion = (1, 0, 0, 0)
    assert armature.keyframe_insert(data_path=path, index=1, frame=1)
    track = armature.animation_data.nla_tracks.new()
    strip = track.strips.new("Lower", 1, armature.animation_data.action)
    strip.blend_type = "REPLACE"
    strip.influence = strip_influence
    armature.animation_data.action_influence = action_influence
    before = [
        (curve.data_path, curve.array_index, [tuple(point.co) for point in curve.keyframe_points])
        for _, curve in action_fcurves(armature)
    ]

    key_tool = load_skill("blender-animation", "set_pose_bone_keyframe")
    result = key_tool.main(armature_name=armature.name, bone_name=BONE, channel="rotation_quaternion", index=1, frame=5)

    assert not result["success"]
    assert result["context"]["mutation_applied"] is False
    assert [
        (curve.data_path, curve.array_index, [tuple(point.co) for point in curve.keyframe_points])
        for _, curve in action_fcurves(armature)
    ] == before


def _render_fixture(armature):
    # Explicit skin weights, emission and an orthographic camera isolate pose
    # movement from rigging heuristics, lighting noise and framing changes.
    name = "PoseMarker"
    _call(
        "blender-data-geometry",
        "create_mesh_from_data",
        name=name,
        vertices=[[-0.4, -0.4, 0], [0.4, -0.4, 0], [0.4, 0.4, 0], [-0.4, 0.4, 0]],
        faces=[[0, 1, 2, 3]],
    )
    marker = bpy.data.objects[name]
    marker.vertex_groups.new(name=BONE).add([0, 1, 2, 3], 1.0, "REPLACE")
    _call("blender-rigging", "bind_mesh_to_armature", mesh_name=name, armature_name=armature.name, method="modifier")
    material = bpy.data.materials.new("RedEmission")
    if material.node_tree is None:
        material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (1, 0.02, 0.01, 1)
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    marker.data.materials.append(material)

    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new("PoseCamera")
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 4
    camera = bpy.data.objects.new("PoseCamera", camera_data)
    scene.collection.objects.link(camera)
    camera.location.z = 5
    scene.camera = camera
    scene.world = None
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"


def _wait_for_render(job_id):
    deadline = time.monotonic() + 300
    while True:
        job = _call("blender-render", "get_render_job", job_id=job_id)
        if job["status"] == "completed":
            return job
        if job["status"] != "running" or time.monotonic() >= deadline:
            logs = {
                key: Path(job[key]).read_text(errors="replace")[-1500:]
                for key in ("stdout_path", "stderr_path")
                if job.get(key) and Path(job[key]).is_file()
            }
            pytest.fail(f"Pose render did not complete: {job!r}, {logs!r}")
        time.sleep(0.2)


def _red_signal(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        assert tuple(image.size) == (RESOLUTION, RESOLUTION)
        pixels = image.pixels[:]
        assert len(pixels) == RESOLUTION * RESOLUTION * 4
        assert all(math.isfinite(value) for value in pixels)

        def region(x_center):
            samples = []
            for y in range(15, 18):
                for x in range(x_center - 1, x_center + 2):
                    offset = 4 * (y * RESOLUTION + x)
                    red, green, blue = pixels[offset : offset + 3]
                    samples.append(red - max(green, blue))
            return sum(samples) / len(samples)

        return region(8), region(24)
    finally:
        bpy.data.images.remove(image)


def test_pose_keyframes_move_the_skinned_marker_in_decoded_renders(tmp_path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    armature = _rig("RenderRig")
    _render_fixture(armature)
    _call("blender-animation", "set_current_frame", frame=7)
    first = _pose_key(armature, 1, -1.0)
    last = _pose_key(armature, 3, 1.0)
    assert first["frame_current"] == last["frame_current"] == 7
    keys = _call("blender-animation", "get_keyframes", object_name=armature.name, data_path=first["data_path"])
    assert [(curve["array_index"], curve["frames"]) for curve in keys["fcurves"]] == [(0, [1, 3])]
    for frame, x in ((1, -1), (3, 1)):
        _call("blender-animation", "set_current_frame", frame=frame)
        assert _pose_x(armature, frame) == pytest.approx(x)

    _call("blender-scene", "save_scene", filepath=str(tmp_path / "keyed-pose.blend"))
    job = _call(
        "blender-render",
        "start_render_job",
        output_pattern=str(tmp_path / "pose_####"),
        start_frame=1,
        end_frame=3,
        step=2,
        resume_missing=False,
        device="CPU",
        save_before_render=False,
        factory_startup=True,
        output_format="PNG",
    )
    job_id = job["job_id"]
    try:
        completed = _wait_for_render(job_id)
        assert completed["expected_frame_count"] == completed["written_frame_count"] == 2
        assert sorted(path.name for path in tmp_path.glob("pose_*.png")) == ["pose_0001.png", "pose_0003.png"]
        left, right = _red_signal(tmp_path / "pose_0001.png")
        assert left > 0.6 and abs(right) < 0.05
        left, right = _red_signal(tmp_path / "pose_0003.png")
        assert abs(left) < 0.05 and right > 0.6
    finally:
        _render_job_ops.cancel_render_job(job_id)
        _render_job_ops._JOBS.pop(job_id, None)


def test_explicit_pose_interpolation_survives_reopen(tmp_path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = _rig("Timing")
    _pose_key(rig, 1, 0.0, interpolation="CONSTANT")
    bpy.context.scene.frame_set(25)
    _pose_key(rig, 25, 1.0, interpolation="LINEAR")
    bpy.context.scene.frame_set(1)
    # Changing only the outgoing segment must neither insert a duplicate
    # key nor affect the next key in the same assigned slot.
    assert _pose_key(rig, 1, 0.0, interpolation="LINEAR")["mutation_applied"]
    assert not _pose_key(rig, 1, 0.0, interpolation="LINEAR")["mutation_applied"]
    path = str(tmp_path / "timing.blend")
    _call("blender-scene", "save_scene", filepath=path)
    _call("blender-scene", "open_scene", filepath=path)
    rig = bpy.data.objects["Timing"]
    points = [point for _, curve in action_fcurves(rig) for point in curve.keyframe_points]
    assert [p.interpolation for p in points] == ["LINEAR", "LINEAR"]
    for frame in (1, 7, 13, 19, 25):
        bpy.context.scene.frame_set(frame)
        assert _pose_x(rig, frame) == pytest.approx((frame - 1) / 24, abs=1e-6)
