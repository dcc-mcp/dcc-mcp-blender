"""E2E tests for Action lifecycle, layered F-curves, NLA track state, and retiming.

Run inside a real Blender interpreter. Every mutation is verified by reading
state back off the Blender data-blocks, not just off the tool response.
"""

from __future__ import annotations

import pytest

bpy = pytest.importorskip("bpy", reason="bpy not available - run inside Blender Python interpreter")

pytestmark = pytest.mark.e2e

from tests.e2e.conftest import load_skill  # noqa: E402


def _new_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _cube(name="E2E Cube"):
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.active_object
    obj.name = name
    return obj


class TestAnimationDataE2E:
    def setup_method(self):
        _new_scene()

    def _skill(self, name):
        return load_skill("blender-animation", name)

    def test_action_create_assign_rename_duplicate_and_orphan_cleanup(self):
        obj = _cube()
        manage = self._skill("manage_animation_action")

        created = manage.manage_animation_action(operation="create", action_name="Walk")
        assert created["success"] is True, created.get("error")
        assert created["context"]["action"]["users"] == 0
        assert created["context"]["object"]["active_action"] is None

        assigned = manage.manage_animation_action(operation="assign", action_name="Walk", object_name=obj.name)
        assert assigned["success"] is True, assigned.get("error")
        assert obj.animation_data.action.name == "Walk"
        assert assigned["context"]["action"]["users"] >= 1

        renamed = manage.manage_animation_action(
            operation="rename", action_name="Walk", new_name="Run", object_name=obj.name
        )
        assert renamed["success"] is True, renamed.get("error")
        assert obj.animation_data.action.name == "Run"

        duplicated = manage.manage_animation_action(operation="duplicate", action_name="Run", new_name="RunCopy")
        assert duplicated["success"] is True, duplicated.get("error")
        assert bpy.data.actions.get("RunCopy") is not None
        assert duplicated["context"]["action"]["users"] == 0

        blocked = manage.manage_animation_action(operation="remove", action_name="Run")
        assert blocked["success"] is False
        assert "still in use" in blocked["message"].lower()

        wrong_unassign = manage.manage_animation_action(
            operation="unassign", action_name="RunCopy", object_name=obj.name
        )
        assert wrong_unassign["success"] is False
        assert obj.animation_data.action.name == "Run"

        fake_user = manage.manage_animation_action(operation="unassign", action_name="Run", object_name=obj.name)
        assert fake_user["success"] is True, fake_user.get("error")
        obj.animation_data.action = bpy.data.actions["Run"]
        bpy.data.actions["Run"].use_fake_user = True
        guarded = manage.manage_animation_action(operation="remove", action_name="Run")
        assert guarded["success"] is False
        assert "fake user" in guarded["message"].lower()
        bpy.data.actions["Run"].use_fake_user = False

        cleared = self._skill("manage_animation_data").manage_animation_data(object_name=obj.name, operation="clear")
        assert cleared["success"] is True, cleared.get("error")
        assert obj.animation_data.action is None
        assert bpy.data.actions.get("Run") is not None
        assert bpy.data.actions.get("RunCopy") is not None

        # Both Actions are now zero-user; clear fake users if Blender set them.
        for action in (bpy.data.actions["Run"], bpy.data.actions["RunCopy"]):
            action.use_fake_user = False
            assert manage.manage_animation_action(operation="remove", action_name=action.name)["success"] is True
        assert len(bpy.data.actions) == 0

    def test_layered_fcurve_inspection_modifiers_and_retiming(self):
        obj = _cube()
        obj.location = (0.0, 0.0, 0.0)
        obj.keyframe_insert(data_path="location", frame=1)
        obj.location = (2.0, 0.0, 0.0)
        obj.keyframe_insert(data_path="location", frame=10)
        action = obj.animation_data.action
        assert action is not None

        inspect = self._skill("inspect_animation_fcurves")
        details = inspect.inspect_animation_fcurves(
            action_name=action.name, data_path="location", include_keyframes=True
        )
        assert details["success"] is True, details.get("error")
        assert details["context"]["action"]["users"] >= 1
        assert details["context"]["keyframe_range"] == [pytest.approx(1.0), pytest.approx(10.0)]
        assert details["context"]["count"] >= 1
        if getattr(action, "slots", None):
            assert len(details["context"]["slots"]) >= 1

        modifier = self._skill("set_action_fcurve_modifier")
        added = modifier.set_action_fcurve_modifier(
            action_name=action.name, operation="add", data_path="location", modifier_type="CYCLES", muted=True
        )
        assert added["success"] is True, added.get("error")
        assert added["context"]["count"] >= 1

        read_back = inspect.inspect_animation_fcurves(action_name=action.name, data_path="location")
        assert read_back["success"] is True
        assert any(
            m["type"] == "CYCLES" and m["mute"] is True for f in read_back["context"]["fcurves"] for m in f["modifiers"]
        )

        missing_index = modifier.set_action_fcurve_modifier(
            action_name=action.name, operation="update", data_path="location", muted=False
        )
        assert missing_index["success"] is False
        assert "modifier_index" in missing_index["message"]

        updated = modifier.set_action_fcurve_modifier(
            action_name=action.name,
            operation="update",
            data_path="location",
            modifier_index=0,
            muted=False,
        )
        assert updated["success"] is True, updated.get("error")
        assert updated["context"]["affected"][0]["modifier"] == {"type": "CYCLES", "mute": False}

        removed = modifier.set_action_fcurve_modifier(
            action_name=action.name,
            operation="remove",
            data_path="location",
            modifier_index=0,
        )
        assert removed["success"] is True, removed.get("error")
        assert removed["context"]["affected"][0]["modifier"] == {"type": "CYCLES", "mute": False}
        after_remove = inspect.inspect_animation_fcurves(action_name=action.name, data_path="location")
        assert all(f["modifiers"] == [] for f in after_remove["context"]["fcurves"])

        # Re-add a CYCLES modifier so the remaining E2E assertions still apply.
        readded = modifier.set_action_fcurve_modifier(
            action_name=action.name, operation="add", data_path="location", modifier_type="CYCLES", muted=True
        )
        assert readded["success"] is True, readded.get("error")

        retimed = self._skill("retime_animation").retime_animation(
            object_name=obj.name, frame_start=1, frame_end=10, scale=2.0, offset=5.0
        )
        assert retimed["success"] is True, retimed.get("error")
        assert retimed["context"]["changed_count"] >= 2
        after = inspect.inspect_animation_fcurves(action_name=action.name, data_path="location")
        assert after["context"]["keyframe_range"] == [pytest.approx(6.0), pytest.approx(24.0)]

    def test_nla_track_mute_solo_reorder_and_blending(self):
        obj = _cube()
        action = bpy.data.actions.new("E2E Action")
        tracks = self._skill("add_nla_track")
        strips = self._skill("add_nla_strip")
        for name in ("Base", "Overlay"):
            assert tracks.add_nla_track(object_name=obj.name, track_name=name)["success"] is True
            assert (
                strips.add_nla_strip(object_name=obj.name, action_name=action.name, track_name=name, frame_start=1)[
                    "success"
                ]
                is True
            )

        set_strip = self._skill("set_nla_strip")
        overlay_strip_name = obj.animation_data.nla_tracks["Overlay"].strips[0].name
        blended = set_strip.set_nla_strip(
            object_name=obj.name,
            strip_name=overlay_strip_name,
            track_name="Overlay",
            blend_type="ADD",
            influence=0.25,
            muted=True,
        )
        assert blended["success"] is True, blended.get("error")
        overlay = obj.animation_data.nla_tracks["Overlay"].strips[0]
        assert overlay.blend_type == "ADD"
        assert overlay.influence == pytest.approx(0.25)
        assert overlay.mute is True

        base_track = obj.animation_data.nla_tracks["Base"]
        base_track.lock = True
        base_strip = base_track.strips[0]
        base_strip.use_reverse = True
        base_strip.use_auto_blend = True
        muted_track = self._skill("set_nla_track").set_nla_track(
            object_name=obj.name, track_name="Base", muted=True, move_to_index=1
        )
        assert muted_track["success"] is True, muted_track.get("error")
        assert obj.animation_data.nla_tracks["Base"].mute is True
        assert [t.name for t in obj.animation_data.nla_tracks] == ["Overlay", "Base"]
        assert len(obj.animation_data.nla_tracks["Overlay"].strips) == 1
        assert len(obj.animation_data.nla_tracks["Base"].strips) == 1

        # Reorder fidelity: every track flag and strip property survives rebuild.
        rebuilt_base = obj.animation_data.nla_tracks["Base"]
        assert rebuilt_base.mute is True
        assert rebuilt_base.lock is True
        rebuilt_strip = rebuilt_base.strips[0]
        assert rebuilt_strip.name == base_strip.name
        assert rebuilt_strip.action == action
        assert rebuilt_strip.frame_start == pytest.approx(base_strip.frame_start)
        assert rebuilt_strip.blend_type == base_strip.blend_type
        assert rebuilt_strip.influence == pytest.approx(base_strip.influence)
        assert rebuilt_strip.mute == base_strip.mute
        assert rebuilt_strip.use_reverse is True
        assert rebuilt_strip.use_auto_blend is True
        overlay_strip = obj.animation_data.nla_tracks["Overlay"].strips[0]
        assert overlay_strip.blend_type == "ADD"
        assert overlay_strip.influence == pytest.approx(0.25)
        assert overlay_strip.mute is True

    def test_markers_dependencies_and_animation_data_create(self):
        obj = _cube()
        obj.keyframe_insert(data_path="location", frame=1)
        marker = bpy.context.scene.timeline_markers.new("Start", frame=1)
        assert marker is not None

        deps = self._skill("inspect_animation_dependencies").inspect_animation_dependencies(object_name=obj.name)
        assert deps["success"] is True, deps.get("error")
        assert deps["context"]["frame_start"] == bpy.context.scene.frame_start
        assert any(m["name"] == "Start" and m["frame"] == 1 for m in deps["context"]["markers"])
        assert any(entry["owners"] for entry in deps["context"]["action_users"])

        self._skill("manage_animation_data").manage_animation_data(object_name=obj.name, operation="clear")
        assert obj.animation_data.action is None
        created = self._skill("manage_animation_data").manage_animation_data(object_name=obj.name, operation="create")
        assert created["success"] is True, created.get("error")
        assert created["context"]["has_animation_data"] is True
        assert obj.animation_data is not None
