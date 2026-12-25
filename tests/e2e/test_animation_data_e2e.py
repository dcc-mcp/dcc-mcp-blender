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
        base_strip.name = "Custom Base Strip"
        base_strip.use_reverse = True
        base_strip.use_auto_blend = True
        base_strip.frame_start = 1.0
        base_strip.frame_end = 2.4
        second_base = base_track.strips.new("Adjacent Float Strip", 3, action)
        second_base.frame_start = 2.5
        second_base.frame_end = 4.0

        # Snapshot expected values into plain Python dicts before set_nla_track:
        # rebuilding the stack frees the original NlaStrip C structs.
        expected_first = {
            "name": str(base_strip.name),
            "frame_start": float(base_strip.frame_start),
            "frame_end": float(base_strip.frame_end),
            "blend_type": str(base_strip.blend_type),
            "influence": float(base_strip.influence),
            "mute": bool(base_strip.mute),
        }
        expected_second = {
            "name": str(second_base.name),
            "frame_start": float(second_base.frame_start),
            "frame_end": float(second_base.frame_end),
        }

        set_track = self._skill("set_nla_track")
        bad_move = set_track.set_nla_track(object_name=obj.name, track_name="Base", muted=True, move_to_index=99)
        assert bad_move["success"] is False
        assert obj.animation_data.nla_tracks["Base"].mute is False

        muted_track = set_track.set_nla_track(object_name=obj.name, track_name="Base", muted=True, move_to_index=1)
        assert muted_track["success"] is True, muted_track.get("error")
        assert obj.animation_data.nla_tracks["Base"].mute is True
        assert [t.name for t in obj.animation_data.nla_tracks] == ["Overlay", "Base"]
        assert len(obj.animation_data.nla_tracks["Overlay"].strips) == 1
        assert len(obj.animation_data.nla_tracks["Base"].strips) == 2

        # Reorder fidelity: every track flag and strip property survives rebuild.
        rebuilt_base = obj.animation_data.nla_tracks["Base"]
        assert rebuilt_base.mute is True
        assert rebuilt_base.lock is True
        rebuilt_strip = rebuilt_base.strips[0]
        assert rebuilt_strip.name == expected_first["name"]
        assert rebuilt_strip.action == action
        assert rebuilt_strip.frame_start == pytest.approx(expected_first["frame_start"])
        assert rebuilt_strip.frame_end == pytest.approx(expected_first["frame_end"])
        assert rebuilt_strip.blend_type == expected_first["blend_type"]
        assert rebuilt_strip.influence == pytest.approx(expected_first["influence"])
        assert rebuilt_strip.mute is expected_first["mute"]
        assert rebuilt_strip.use_reverse is True
        assert rebuilt_strip.use_auto_blend is True
        rebuilt_second = rebuilt_base.strips[1]
        assert rebuilt_second.name == expected_second["name"]
        assert rebuilt_second.frame_start == pytest.approx(expected_second["frame_start"])
        assert rebuilt_second.frame_end == pytest.approx(expected_second["frame_end"])
        overlay_strip = obj.animation_data.nla_tracks["Overlay"].strips[0]
        assert overlay_strip.blend_type == "ADD"
        assert overlay_strip.influence == pytest.approx(0.25)
        assert overlay_strip.mute is True

        # Strip-owned animated influence must not be silently wiped on hosts
        # without NlaTracks.move (Blender 5.x).
        if not callable(getattr(obj.animation_data.nla_tracks, "move", None)):
            overlay_strip.use_animated_influence = True
            overlay_strip.influence = 0.2
            overlay_strip.keyframe_insert(data_path="influence", frame=1)
            overlay_strip.influence = 0.9
            overlay_strip.keyframe_insert(data_path="influence", frame=5)
            refused = set_track.set_nla_track(object_name=obj.name, track_name="Overlay", is_solo=True, move_to_index=1)
            assert refused["success"] is False
            assert obj.animation_data.nla_tracks["Overlay"].is_solo is False
            assert [t.name for t in obj.animation_data.nla_tracks] == ["Overlay", "Base"]
            assert len(obj.animation_data.nla_tracks["Overlay"].strips[0].fcurves[0].keyframe_points) == 2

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

    def test_shared_layered_slots_and_collision_guard(self):
        shared = bpy.data.actions.new("SharedLayered")
        slots = getattr(shared, "slots", None)
        if slots is None or not callable(getattr(slots, "new", None)):
            pytest.skip("Action slots require Blender 4.4+")

        cube1 = _cube("Cube1")
        cube2 = _cube("Cube2")
        cube1.animation_data_create()
        cube1.animation_data.action = shared
        cube2.animation_data_create()
        cube2.animation_data.action = shared

        if getattr(cube1.animation_data, "action_slot", None) is None:
            cube1.animation_data.action_slot = slots.new(id_type="OBJECT", name="Cube1")
        slot2 = slots.new(id_type="OBJECT", name="Cube2")
        cube2.animation_data.action_slot = slot2
        slot2_id = slot2.identifier

        cube1.location = (0.0, 0.0, 0.0)
        cube1.keyframe_insert(data_path="location", index=0, frame=1)
        cube1.location = (4.0, 0.0, 0.0)
        cube1.keyframe_insert(data_path="location", index=0, frame=10)

        cube2.location = (1.0, 0.0, 0.0)
        cube2.keyframe_insert(data_path="location", index=0, frame=1)
        cube2.location = (5.0, 0.0, 0.0)
        cube2.keyframe_insert(data_path="location", index=0, frame=10)

        # Re-assigning the same shared Action must preserve Cube2's second slot.
        manage = self._skill("manage_animation_action")
        reassigned = manage.manage_animation_action(operation="assign", action_name=shared.name, object_name=cube2.name)
        assert reassigned["success"] is True, reassigned.get("error")
        assert cube2.animation_data.action_slot.identifier == slot2_id

        inspect = self._skill("inspect_animation_fcurves")
        all_slots = inspect.inspect_animation_fcurves(action_name=shared.name, include_keyframes=True)
        assert all_slots["success"] is True, all_slots.get("error")
        assert all_slots["context"]["count"] == 2

        # Object-scoped retiming only moves Cube1's assigned slot.
        retime = self._skill("retime_animation")
        retimed_c1 = retime.retime_animation(
            object_name=cube1.name, frame_start=1, frame_end=10, scale=1.0, offset=20.0
        )
        assert retimed_c1["success"] is True, retimed_c1.get("error")
        assert retimed_c1["context"]["changed_count"] == 2
        c2_after = inspect.inspect_animation_fcurves(
            action_name=shared.name, slot_identifier=slot2_id, include_keyframes=True
        )
        assert [k["frame"] for k in c2_after["context"]["fcurves"][0]["keyframes"]] == [
            pytest.approx(1.0),
            pytest.approx(10.0),
        ]

        # Keyframe collision guard prevents FCurve.update() from merging keys.
        collided = retime.retime_animation(object_name=cube2.name, frame_start=1, frame_end=1, scale=1.0, offset=9.0)
        assert collided["success"] is False
        assert "collision" in collided["message"].lower()
        c2_intact = inspect.inspect_animation_fcurves(
            action_name=shared.name, slot_identifier=slot2_id, include_keyframes=True
        )
        assert len(c2_intact["context"]["fcurves"][0]["keyframes"]) == 2

        # Moving frame 1 past frame 10 triggers BezTriple sorting; readback must
        # report the moved frame (15.0), not the stationary frame (10.0).
        sorted_move = retime.retime_animation(
            object_name=cube2.name, frame_start=1, frame_end=1, scale=1.0, offset=14.0
        )
        assert sorted_move["success"] is True, sorted_move.get("error")
        assert sorted_move["context"]["readback"][0]["frame"] == pytest.approx(15.0)

    def test_multi_curve_atomic_modifier_preflight(self):
        cube = _cube("ModifierCube")
        cube.location = (0.0, 0.0, 0.0)
        cube.keyframe_insert(data_path="location", index=0, frame=1)
        cube.keyframe_insert(data_path="location", index=1, frame=1)
        anim_data = cube.animation_data
        action = anim_data.action
        slot = getattr(anim_data, "action_slot", None)
        slot_id = getattr(slot, "identifier", None) if slot is not None else None

        modifier = self._skill("set_action_fcurve_modifier")
        assert (
            modifier.set_action_fcurve_modifier(
                action_name=action.name,
                operation="add",
                data_path="location",
                array_index=0,
                modifier_type="CYCLES",
                slot_identifier=slot_id,
            )["success"]
            is True
        )
        assert (
            modifier.set_action_fcurve_modifier(
                action_name=action.name,
                operation="add",
                data_path="location",
                array_index=0,
                modifier_type="NOISE",
                slot_identifier=slot_id,
            )["success"]
            is True
        )
        atomic_fail = modifier.set_action_fcurve_modifier(
            action_name=action.name,
            operation="remove",
            data_path="location",
            modifier_index=0,
            slot_identifier=slot_id,
        )
        assert atomic_fail["success"] is False
        inspect = self._skill("inspect_animation_fcurves")
        x_curve = inspect.inspect_animation_fcurves(
            action_name=action.name, data_path="location", array_index=0, slot_identifier=slot_id
        )
        assert [m["type"] for m in x_curve["context"]["fcurves"][0]["modifiers"]] == ["CYCLES", "NOISE"]
