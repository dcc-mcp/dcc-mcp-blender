"""Test pose keyframe preflight and readback failure at the host interface."""

from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.conftest import load_and_call

SCRIPT = "blender-animation/scripts/set_pose_bone_keyframe.py"
DEFAULTS = {"armature_name": "Rig", "bone_name": "Bone", "channel": "location", "index": 0, "frame": 24}


@pytest.fixture
def host():
    bone = SimpleNamespace(
        name="Bone",
        location=(1.25, 0.0, 0.0),
        rotation_mode="QUATERNION",
        is_property_readonly=Mock(return_value=False),
        path_from_id=Mock(return_value='pose.bones["Bone"].location'),
    )
    tracks = []
    armature = SimpleNamespace(
        name="Rig",
        type="ARMATURE",
        mode="OBJECT",
        is_editable=True,
        pose=SimpleNamespace(bones={"Bone": bone}),
        animation_data=None,
        nla_tracks=tracks,
        keyframe_insert=Mock(return_value=True),
    )
    scene = SimpleNamespace(frame_current=7, frame_subframe=0.25)
    return SimpleNamespace(data=SimpleNamespace(objects={"Rig": armature}), context=SimpleNamespace(scene=scene))


def _call(host, **changes):
    bpy = ModuleType("bpy")
    bpy.data = host.data
    bpy.context = host.context
    return load_and_call(SCRIPT, bpy, **dict(DEFAULTS, **changes))


def _with_action(armature, *, assigned=True, frames=(), lock=False):
    curve = SimpleNamespace(
        data_path='pose.bones["Bone"].location',
        array_index=0,
        lock=lock,
        group=None,
        keyframe_points=[SimpleNamespace(co=(frame, 0.5)) for frame in frames],
    )
    slot = SimpleNamespace(handle=1)
    bag = SimpleNamespace(slot_handle=1, fcurves=[curve])
    strip = SimpleNamespace(channelbags=[bag])
    layer = SimpleNamespace(strips=[strip])
    action = SimpleNamespace(name="Action", is_editable=True, is_action_layered=True, layers=[layer], slots=[slot])
    armature.animation_data = SimpleNamespace(
        action=action,
        action_slot=slot if assigned else None,
        use_tweak_mode=False,
        use_nla=True,
        action_blend_type="REPLACE",
        action_influence=1.0,
        nla_tracks=armature.nla_tracks,
    )


def _simulate_insert(armature, frame, value, *, data_path='pose.bones["Bone"].location', index=0):
    animation = armature.animation_data
    for layer in animation.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                if bag.slot_handle != animation.action_slot.handle:
                    continue
                for curve in bag.fcurves:
                    if curve.data_path != data_path or curve.array_index != index:
                        continue
                    curve.keyframe_points = [point for point in curve.keyframe_points if point.co[0] != frame]
                    curve.keyframe_points.append(SimpleNamespace(co=(frame, value), interpolation="BEZIER"))
                    return
                bag.fcurves.append(
                    SimpleNamespace(
                        data_path=data_path,
                        array_index=index,
                        keyframe_points=[SimpleNamespace(co=(frame, value), interpolation="BEZIER")],
                        lock=False,
                        group=None,
                    )
                )
                return


def test_key_sibling_component_in_same_bag(host):
    armature = host.data.objects["Rig"]
    _with_action(armature, frames=(24.0,))
    _install_fake_insert(host)
    result = _call(host, index=1)
    assert result["success"], result
    assert result["context"]["array_index"] == 1
    assert _call(host, index=1)["context"]["mutation_applied"] is False


def test_split_pose_channel_stays_blocked(host):
    armature = host.data.objects["Rig"]
    _with_action(armature, frames=(24.0,))
    strip = armature.animation_data.action.layers[0].strips[0]
    sibling = SimpleNamespace(array_index=1, data_path=strip.channelbags[0].fcurves[0].data_path)
    strip.channelbags.append(SimpleNamespace(slot_handle=1, fcurves=[sibling]))
    assert not _call(host)["success"]
    armature.keyframe_insert.assert_not_called()


def _install_fake_insert(host):
    armature = host.data.objects["Rig"]

    def insert(*, data_path, index, frame, group):
        _simulate_insert(armature, frame, armature.pose.bones["Bone"].location[index], data_path=data_path, index=index)
        return True

    armature.keyframe_insert.side_effect = insert


@pytest.mark.parametrize(
    "arguments",
    [
        {"frame": True},
        {"frame": 23.5},
        {"frame": 1048575},
        {"index": False},
        {"index": -1},
        {"index": 3},
        {"channel": "matrix_basis"},
        {"channel": "rotation_euler"},
        {"bone_name": "Missing"},
    ],
)
def test_invalid_pose_key_does_not_allocate_or_insert(host, arguments):
    result = _call(host, **arguments)
    assert not result["success"]
    assert result["context"]["mutation_applied"] is False
    armature = host.data.objects["Rig"]
    assert armature.animation_data is None
    armature.keyframe_insert.assert_not_called()


@pytest.mark.parametrize("condition", ["unassigned", "tweak", "locked", "subframe", "duplicate"])
def test_unsafe_existing_action_is_rejected_before_insert(host, condition):
    armature = host.data.objects["Rig"]
    frames = {"subframe": (24.005,), "duplicate": (24.0, 24.0)}.get(condition, (24.0,))
    _with_action(armature, assigned=condition != "unassigned", frames=frames, lock=condition == "locked")
    armature.animation_data.use_tweak_mode = condition == "tweak"
    result = _call(host)
    assert not result["success"]
    assert result["context"]["error_code"] == "invalid_pose_keyframe"
    assert result["context"]["mutation_applied"] is False
    armature.keyframe_insert.assert_not_called()


@pytest.mark.parametrize(
    ("blend_type", "influence", "muted"),
    [
        ("REPLACE", 0.5, False),
        ("ADD", 1.0, False),
        ("REPLACE", 1.0, False),
        ("REPLACE", 0.5, True),
        ("REPLACE", 0.5, "strip"),
    ],
)
def test_nla_configuration_cannot_change_or_remap_keyed_values(host, blend_type, influence, muted):
    armature = host.data.objects["Rig"]
    _with_action(armature)
    _install_fake_insert(host)
    track = SimpleNamespace(
        mute=False,
        strips=[SimpleNamespace(mute=muted == "strip_muted", blend_type=blend_type, influence=influence)],
    )
    armature.nla_tracks.append(track)
    expected = (blend_type != "REPLACE" or influence != 1.0) and muted != "strip_muted"
    result = _call(host, frame=25)
    if expected:
        assert not result["success"]
        assert result["context"]["error_code"] == "invalid_pose_keyframe"
        assert "Active action uses" in result["message"] or "NLA strip uses" in result["message"]
        assert result["context"]["mutation_applied"] is False
        armature.keyframe_insert.assert_not_called()
    else:
        assert result["success"], result
        armature.keyframe_insert.assert_called_once()
    assert (host.context.scene.frame_current, host.context.scene.frame_subframe) == (7, 0.25)


def test_active_action_settings_without_tracks_still_allow_keying(host):
    armature = host.data.objects["Rig"]
    _with_action(armature)
    _install_fake_insert(host)
    armature.animation_data.action_blend_type = "ADD"
    armature.animation_data.action_influence = 0.5

    result = _call(host, frame=25)

    assert result["success"], result
    armature.keyframe_insert.assert_called_once()


def test_native_success_with_incorrect_key_value_is_an_error(host):
    armature = host.data.objects["Rig"]
    _with_action(armature, frames=(24.0,))
    _install_fake_insert(host)
    original_insert = armature.keyframe_insert.side_effect

    def wrong_value(**kwargs):
        original_insert(**kwargs)
        armature.animation_data.action.layers[0].strips[0].channelbags[0].fcurves[0].keyframe_points[0].co = (24.0, 0.5)
        return True

    armature.keyframe_insert.side_effect = wrong_value

    result = _call(host)

    assert not result["success"]
    assert result["context"]["error_code"] == "pose_keyframe_not_verified"
    assert result["context"]["mutation_applied"] is None
    armature.keyframe_insert.assert_called_once_with(
        data_path='pose.bones["Bone"].location', index=0, frame=24, group="Bone"
    )
    assert (host.context.scene.frame_current, host.context.scene.frame_subframe) == (7, 0.25)


@pytest.mark.parametrize(
    "original, target, stored, valid",
    [
        (-0.02500000037252903, 0.012016478925943375, 0.012016480788588524, True),
        (None, 0.012016478925943375, 0.012016480788588524, False),
        (-0.02500000037252903, 0.012016478925943375, 0.01201647985726595, False),
        (1.0, 1e-12, 0.0, False),
    ],
)
def test_verify_float_replacement_delta(original, target, stored, valid):
    from dcc_mcp_blender._armature_pose_ops import _matches_key_value

    assert _matches_key_value(original, target, stored) is valid


def test_invalid_interpolation_refuses_before_mutation(host):
    result = _call(host, interpolation="CUBIC")
    assert not result["success"]
    host.data.objects["Rig"].keyframe_insert.assert_not_called()


def test_interpolation_only_change_respects_curve_lock(host):
    rig = host.data.objects["Rig"]
    _with_action(rig, frames=(24,), lock=True)
    rig.pose.bones["Bone"].location = (0.5, 0.0, 0.0)
    result = _call(host, interpolation="LINEAR")
    assert not result["success"]
    rig.keyframe_insert.assert_not_called()
