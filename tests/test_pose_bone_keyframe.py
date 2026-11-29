"""Test pose keyframe preflight and readback failure at the host interface."""

from types import SimpleNamespace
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
    armature = SimpleNamespace(
        name="Rig",
        type="ARMATURE",
        mode="OBJECT",
        is_editable=True,
        pose=SimpleNamespace(bones={"Bone": bone}),
        animation_data=None,
        keyframe_insert=Mock(return_value=True),
    )
    scene = SimpleNamespace(frame_current=7, frame_subframe=0.25)
    return SimpleNamespace(data=SimpleNamespace(objects={"Rig": armature}), context=SimpleNamespace(scene=scene))


def _call(host, **changes):
    return load_and_call(SCRIPT, host, **dict(DEFAULTS, **changes))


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
        action=action, action_slot=slot if assigned else None, use_tweak_mode=False
    )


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


def test_native_success_with_incorrect_key_value_is_an_error(host):
    armature = host.data.objects["Rig"]
    _with_action(armature, frames=(24.0,))

    result = _call(host)

    assert not result["success"]
    assert result["context"]["error_code"] == "pose_keyframe_not_verified"
    assert result["context"]["mutation_applied"] is None
    armature.keyframe_insert.assert_called_once_with(
        data_path='pose.bones["Bone"].location', index=0, frame=24, group="Bone"
    )
    assert (host.context.scene.frame_current, host.context.scene.frame_subframe) == (7, 0.25)
