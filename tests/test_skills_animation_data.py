"""Unit tests for the expanded animation data / Action / NLA track contracts."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import yaml

from tests.conftest import load_and_call
from tests.test_skills_nla import (
    ANIMATION_PATH,
    SKILL,
    _Action,
    _ActionCollection,
    _bpy_with_objects,
    _Fcurve,
    _make_object,
    _object_with_tracks,
    _TrackCollection,
)


def _call(script, bpy, **kwargs):
    return load_and_call(f"{SKILL}/scripts/{script}.py", bpy, **kwargs)


class _Modifier:
    def __init__(self, mod_type="CYCLES"):
        self.type = mod_type
        self.mute = False
        self.blend_mode = "REPLACE"
        self.value = 1.0


class _ModifierCollection(list):
    def new(self, mod_type):
        mod = _Modifier(mod_type)
        self.append(mod)
        return mod

    def remove(self, mod):
        list.remove(self, mod)
        # Real Blender invalidates the removed FModifier RNA struct so reading
        # its properties afterwards raises ReferenceError.
        mod.type = None
        mod.mute = None


class _FcurveEx(_Fcurve):
    def __init__(self, data_path, index=0, frames=(), group=None):
        super().__init__(data_path, index, frames)
        self.modifiers = _ModifierCollection()
        self.group = SimpleNamespace(name=group) if group else None
        for frame in frames:
            pass
        for point, frame in zip(self.keyframe_points, frames):
            point.interpolation = "BEZIER"


class _ActionEx(_Action):
    def __init__(self, name, fcurves=(), users=0, layers=False):
        super().__init__(name, fcurves)
        self.users = users
        self.use_fake_user = False
        self.groups = []
        self.slots = [] if layers else None
        self.layers = [] if layers else None

    def copy(self):
        clone = _ActionEx(self.name + ".copy", list(self.fcurves), users=0)
        clone.use_fake_user = self.use_fake_user
        if getattr(self, "_action_collection", None) is not None:
            self._action_collection.append(clone)
        return clone


class _ActionCollectionEx(_ActionCollection):
    def new(self, name):
        action = _ActionEx(name, users=0)
        self.append(action)
        return action

    def remove(self, action):
        list.remove(self, action)

    def __contains__(self, item):
        if isinstance(item, str):
            return any(getattr(action, "name", None) == item for action in self)
        return list.__contains__(self, item)


class _Slot:
    def __init__(self, identifier="OB1", target_id_type="OBJECT", handle=1):
        self.identifier = identifier
        self.target_id_type = target_id_type
        self.handle = handle
        self.name_display = "Cube"
        self.users = 1


class _ChannelBag:
    def __init__(self, slot_handle=1, fcurves=(), groups=()):
        self.slot_handle = slot_handle
        self.fcurves = list(fcurves)
        self.groups = list(groups)


class _LayeredAction:
    """Minimal Blender 4.4+/5.x layered Action graph."""

    def __init__(self, name, slot_handles=(1,), fcurves_by_handle=None, groups_by_handle=None):
        self.name = name
        self.users = 0
        self.use_fake_user = False
        self.frame_range = (1.0, 10.0)
        self.curve_frame_range = (1.0, 10.0)
        self.slots = [_Slot(identifier=f"OB{h}", target_id_type="OBJECT", handle=h) for h in slot_handles]
        fcurves_by_handle = fcurves_by_handle or {}
        groups_by_handle = groups_by_handle or {}
        self.layers = [
            SimpleNamespace(
                name="Layer",
                strips=[
                    SimpleNamespace(
                        type="KEYFRAME",
                        channelbags=[
                            _ChannelBag(
                                slot_handle=handle,
                                fcurves=fcurves_by_handle.get(handle, []),
                                groups=groups_by_handle.get(handle, []),
                            )
                            for handle in slot_handles
                        ],
                    )
                ],
            )
        ]

    def copy(self):
        clone = _LayeredAction(self.name + ".copy", [s.handle for s in self.slots])
        clone.layers = self.layers
        return clone


class _Markers(list):
    pass


def _bpy_ex(*objects, actions=(), markers=(), action_collection=None):
    bpy = _bpy_with_objects(*objects, actions=_ActionCollectionEx(actions))
    if action_collection is not None:
        bpy.data.actions = action_collection
    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = 100
    bpy.context.scene.timeline_markers = _Markers(markers)
    return bpy


class _BlenderActionCollection(list):
    """Mimic bpy.data.actions: assignment updates user counts and .copy() adds to the file."""

    def __init__(self, actions=()):
        super().__init__(actions)
        self._set_action = None

    def get(self, name):
        for action in self:
            if getattr(action, "name", None) == name:
                return action
        return None

    def __contains__(self, item):
        if isinstance(item, str):
            return self.get(item) is not None
        return list.__contains__(self, item)

    def __setattr__(self, name, value):
        if name == "_set_action":
            previous = getattr(self, "_set_action", None)
            if previous is not None and value is not None and previous is not value:
                previous.users = max(0, previous.users - 1)
                value.users = getattr(value, "users", 0) + 1
        object.__setattr__(self, name, value)

    def append(self, action):
        list.append(self, action)
        extra = list(getattr(action, "_copies", []))
        action._copies = []
        for clone in extra:
            list.append(self, clone)

    def remove(self, action):
        list.remove(self, action)
        if getattr(self, "_set_action", None) is action:
            self._set_action = None


def _animation_data(action=None, tracks=None, create_fn=None, drivers=None, collection=None):
    data = SimpleNamespace(
        action=action,
        action_slot=None,
        nla_tracks=tracks if tracks is not None else _TrackCollection(),
        drivers=drivers or [],
    )
    if collection is not None:
        collection._set_action = action
    if create_fn is not None:
        data.animation_data_create = create_fn
    return data


class TestManageAnimationAction:
    def _tracked(self, action, obj):
        """Wrap animation_data so assigning .action updates mock user counts."""
        data = obj.animation_data
        actions = self.actions

        class _TrackedData:
            def __init__(self, real):
                object.__setattr__(self, "_real", real)

            def __getattr__(self, name):
                return getattr(object.__getattribute__(self, "_real"), name)

            def __setattr__(self, name, value):
                if name == "action":
                    previous = object.__getattribute__(self, "_real").action
                    if previous is not None and previous is not value:
                        previous.users = max(0, previous.users - 1)
                    if value is not None and value is not previous:
                        value.users = getattr(value, "users", 0) + 1
                setattr(object.__getattribute__(self, "_real"), name, value)

        obj.animation_data = _TrackedData(data)
        return actions

    def test_create_and_assign_report_user_counts(self):
        action = _ActionEx("Walk", users=0)
        obj = _object_with_tracks("Cube")
        self.actions = _BlenderActionCollection([action])
        bpy = _bpy_ex(obj, actions=[action], action_collection=self.actions)
        self._tracked(action, obj)

        assigned = _call("manage_animation_action", bpy, operation="assign", action_name="Walk", object_name="Cube")
        assert assigned["success"] is True, assigned.get("error")
        assert obj.animation_data.action is action
        assert assigned["context"]["action"]["users"] == 1
        assert assigned["context"]["object"]["active_action"]["name"] == "Walk"
        assert assigned["context"]["previous_action"] is None

    def test_rename_and_duplicate_reuse_existing_action(self):
        source = _ActionEx("Walk", [_FcurveEx("location", 0, [1, 10])], users=1)
        obj = _object_with_tracks("Cube")
        obj.animation_data.action = source
        self.actions = _BlenderActionCollection([source])
        source._action_collection = self.actions
        bpy = _bpy_ex(obj, actions=[source], action_collection=self.actions)

        renamed = _call("manage_animation_action", bpy, operation="rename", action_name="Walk", new_name="Run")
        assert renamed["success"] is True, renamed.get("error")
        assert source.name == "Run"
        assert obj.animation_data.action is source

        duplicated = _call(
            "manage_animation_action",
            bpy,
            operation="duplicate",
            action_name="Run",
            new_name="RunCopy",
        )
        assert duplicated["success"] is True, duplicated.get("error")
        assert "RunCopy" in bpy.data.actions
        assert duplicated["context"]["action"]["name"] == "RunCopy"

    def test_unassign_and_remove_orphan_cleanup(self):
        action = _ActionEx("Idle", users=1)
        obj = _object_with_tracks("Cube")
        obj.animation_data.action = action
        self.actions = _BlenderActionCollection([action])
        bpy = _bpy_ex(obj, actions=[action], action_collection=self.actions)
        self._tracked(action, obj)

        blocked = _call("manage_animation_action", bpy, operation="remove", action_name="Idle")
        assert blocked["success"] is False
        assert "still in use" in blocked["message"].lower()

        other = _ActionEx("Other", users=1)
        self.actions.append(other)
        wrong = _call("manage_animation_action", bpy, operation="unassign", action_name="Other", object_name="Cube")
        assert wrong["success"] is False
        assert "not assigned" in wrong["message"].lower()
        assert obj.animation_data.action is action

        unassigned = _call("manage_animation_action", bpy, operation="unassign", action_name="Idle", object_name="Cube")
        assert unassigned["success"] is True, unassigned.get("error")
        assert obj.animation_data.action is None
        assert action.users == 0
        # A fake user also guards removal (and keeps users >= 1 in real Blender).
        action.use_fake_user = True
        action.users = 1
        guarded = _call("manage_animation_action", bpy, operation="remove", action_name="Idle")
        assert guarded["success"] is False
        assert "fake user" in guarded["message"].lower()

        action.use_fake_user = False
        action.users = 0
        removed = _call("manage_animation_action", bpy, operation="remove", action_name="Idle")
        assert removed["success"] is True, removed.get("error")
        assert bpy.data.actions.get("Idle") is None
        assert [a["name"] for a in removed["context"]["remaining_actions"]] == ["Other"]

    def test_assign_to_layered_action_selects_a_slot(self):
        action = _LayeredAction("Layered", slot_handles=(7,), fcurves_by_handle={7: [_FcurveEx("location", 0, [1])]})
        obj = _make_object("Cube", _animation_data())
        bpy = _bpy_ex(obj, actions=[action])

        result = _call("manage_animation_action", bpy, operation="assign", action_name="Layered", object_name="Cube")
        assert result["success"] is True, result.get("error")
        assert obj.animation_data.action is action
        assert obj.animation_data.action_slot is action.slots[0]
        assert result["context"]["object"]["action_slot"]["identifier"] == "OB7"

    def test_assign_preserves_existing_valid_slot_and_replaces_foreign_slot(self):
        shared = _LayeredAction(
            "Shared",
            slot_handles=(1, 2),
            fcurves_by_handle={
                1: [_FcurveEx("location", 0, [1, 10])],
                2: [_FcurveEx("location", 0, [5, 15])],
            },
        )
        other = _LayeredAction("Other", slot_handles=(9,), fcurves_by_handle={9: [_FcurveEx("scale", 0, [1])]})
        data = _animation_data(action=shared)
        data.action_slot = shared.slots[1]
        cube2 = _make_object("Cube2", data)
        bpy = _bpy_ex(cube2, actions=[shared, other])

        preserved = _call("manage_animation_action", bpy, operation="assign", action_name="Shared", object_name="Cube2")
        assert preserved["success"] is True, preserved.get("error")
        assert cube2.animation_data.action_slot is shared.slots[1]
        assert preserved["context"]["object"]["action_slot"]["identifier"] == "OB2"

        switched = _call("manage_animation_action", bpy, operation="assign", action_name="Other", object_name="Cube2")
        assert switched["success"] is True, switched.get("error")
        assert cube2.animation_data.action is other
        assert cube2.animation_data.action_slot is other.slots[0]
        assert switched["context"]["object"]["action_slot"]["identifier"] == "OB9"

    def test_create_rejects_duplicate_and_invalid_operation(self):
        action = _ActionEx("Walk")
        bpy = _bpy_ex(actions=[action])
        assert _call("manage_animation_action", bpy, operation="create", action_name="Walk")["success"] is False
        result = _call("manage_animation_action", bpy, operation="delete", action_name="Walk")
        assert result["success"] is False
        assert "unsupported operation" in result["message"].lower()


class TestInspectAnimationFcurves:
    def test_reports_groups_slots_ranges_and_modifiers(self):
        curve = _FcurveEx("location", 0, [2, 8], group="Transform")
        curve.modifiers.new("CYCLES")
        action = _ActionEx("Walk", [curve], users=2)
        bpy = _bpy_ex(actions=[action])

        result = _call(
            "inspect_animation_fcurves",
            bpy,
            action_name="Walk",
            include_keyframes=True,
        )
        assert result["success"] is True, result.get("error")
        assert result["context"]["action"]["users"] == 2
        assert result["context"]["keyframe_range"] == [2.0, 8.0]
        assert result["context"]["groups"] == ["Transform"]
        summary = result["context"]["fcurves"][0]
        assert summary["modifiers"][0]["type"] == "CYCLES"
        assert len(summary["keyframes"]) == 2
        assert summary["keyframes"][0]["interpolation"] == "BEZIER"

    def test_layered_action_curves_are_inspected_and_slot_filtered(self):
        curve_ob1 = _FcurveEx("location", 0, [1, 20], group="Body")
        curve_ob2 = _FcurveEx("rotation_euler", 0, [5, 15])
        action = _LayeredAction(
            "Layered",
            slot_handles=(1, 2),
            fcurves_by_handle={1: [curve_ob1], 2: [curve_ob2]},
            groups_by_handle={1: [SimpleNamespace(name="Body")]},
        )
        bpy = _bpy_ex(actions=[action])

        all_curves = _call("inspect_animation_fcurves", bpy, action_name="Layered")
        assert all_curves["success"] is True, all_curves.get("error")
        assert all_curves["context"]["count"] == 2
        assert all_curves["context"]["keyframe_range"] == [1.0, 20.0]
        assert all_curves["context"]["groups"] == ["Body"]
        assert len(all_curves["context"]["slots"]) == 2

        filtered = _call("inspect_animation_fcurves", bpy, action_name="Layered", slot_identifier="OB2")
        assert filtered["success"] is True, filtered.get("error")
        assert [c["data_path"] for c in filtered["context"]["fcurves"]] == ["rotation_euler"]

    def test_unknown_slot_reports_error(self):
        action = _LayeredAction("Layered", slot_handles=(1,))
        bpy = _bpy_ex(actions=[action])
        result = _call("inspect_animation_fcurves", bpy, action_name="Layered", slot_identifier="Ghost")
        assert result["success"] is False
        assert "slot not found" in result["message"].lower()

    def test_blender_45_hybrid_layered_action_does_not_stop_at_legacy_first_slot_fcurves(self):
        curve_ob1 = _FcurveEx("location", 0, [1, 10])
        curve_ob2 = _FcurveEx("scale", 2, [3, 18])
        action = _LayeredAction(
            "Hybrid45",
            slot_handles=(1, 2),
            fcurves_by_handle={1: [curve_ob1], 2: [curve_ob2]},
        )
        # Blender 4.4 / 4.5 LTS exposes both is_action_layered=True and the
        # legacy Action.fcurves collection containing only slot 1's curves.
        action.is_action_layered = True
        action.fcurves = [curve_ob1]
        bpy = _bpy_ex(actions=[action])

        inspected = _call("inspect_animation_fcurves", bpy, action_name="Hybrid45")
        assert inspected["success"] is True, inspected.get("error")
        assert inspected["context"]["count"] == 2
        assert inspected["context"]["action"]["fcurve_count"] == 2
        assert [c["data_path"] for c in inspected["context"]["fcurves"]] == ["location", "scale"]


class TestSetActionFcurveModifier:
    def test_add_update_remove_cycles_modifier(self):
        curve = _FcurveEx("location", 0, [1, 10])
        action = _ActionEx("Walk", [curve])
        bpy = _bpy_ex(actions=[action])

        added = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="add",
            modifier_type="CYCLES",
            muted=True,
        )
        assert added["success"] is True, added.get("error")
        assert len(curve.modifiers) == 1
        assert curve.modifiers[0].mute is True

        updated = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="update",
            modifier_index=0,
            muted=False,
        )
        assert updated["success"] is True, updated.get("error")
        assert curve.modifiers[0].mute is False

        removed = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="remove",
            modifier_index=0,
        )
        assert removed["success"] is True, removed.get("error")
        assert removed["context"]["affected"][0]["modifier"] == {"type": "CYCLES", "mute": False}
        assert len(curve.modifiers) == 0

    def test_update_requires_modifier_index_and_rejects_legacy_mode(self):
        curve = _FcurveEx("location", 0, [1, 10])
        action = _ActionEx("Walk", [curve])
        bpy = _bpy_ex(actions=[action])

        missing = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="update",
            muted=False,
        )
        assert missing["success"] is False
        assert "modifier_index" in missing["message"]

        # Blender 5.x dropped blend_mode on FModifier: readiness must be checked
        # before setattr, otherwise the modifier is left mutated on error.
        del curve.modifiers.new("CYCLES").blend_mode
        rejected = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="update",
            modifier_index=0,
            mode="ADD",
        )
        assert rejected["success"] is False
        assert "unavailable" in rejected["message"].lower()

    def test_unsupported_host_attribute_is_not_silently_ignored(self):
        class _NoBlendMode:
            type = "CYCLES"
            mute = False

        curve = _FcurveEx("location", 0, [1, 10])
        action = _ActionEx("Walk", [curve])
        bpy = _bpy_ex(actions=[action])
        result = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="add",
            modifier_type="CYCLES",
            mode="ADD",
        )
        assert result["success"] is True  # mocked host exposes blend_mode

        # Simulate a host whose modifier has no blend_mode field at all.
        curve.modifiers.new = lambda _type: _NoBlendMode()
        curve.modifiers.remove = lambda mod: None
        rejected = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="add",
            modifier_type="CYCLES",
            mode="ADD",
        )
        assert rejected["success"] is False
        assert "unavailable" in rejected["message"].lower()

    def test_multi_curve_remove_and_update_are_atomic_when_one_curve_fails_preflight(self):
        c0 = _FcurveEx("location", 0, [1, 10])
        c0.modifiers.new("CYCLES")
        c0.modifiers.new("NOISE")
        c1 = _FcurveEx("location", 1, [1, 10])
        action = _ActionEx("Walk", [c0, c1])
        bpy = _bpy_ex(actions=[action])

        failed_remove = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="remove",
            data_path="location",
            modifier_index=0,
        )
        assert failed_remove["success"] is False
        assert "modifier not found" in failed_remove["message"].lower()
        assert [m.type for m in c0.modifiers] == ["CYCLES", "NOISE"]

        c1_mod = c1.modifiers.new("CYCLES")
        del c1_mod.blend_mode
        failed_update = _call(
            "set_action_fcurve_modifier",
            bpy,
            action_name="Walk",
            operation="update",
            data_path="location",
            modifier_index=0,
            mode="ADD",
            muted=True,
        )
        assert failed_update["success"] is False
        assert "unavailable" in failed_update["message"].lower()
        assert c0.modifiers[0].blend_mode == "REPLACE"
        assert c0.modifiers[0].mute is False


class TestSetNlaTrack:
    def test_mute_solo_and_reorder_by_name_on_modern_blender(self):
        tracks = _TrackCollection()
        first = tracks.new()
        first.name = "Base"
        second = tracks.new()
        second.name = "Overlay"
        obj = _make_object("Cube", _animation_data(tracks=tracks))
        bpy = _bpy_ex(obj)

        result = _call(
            "set_nla_track",
            bpy,
            object_name="Cube",
            track_name="Base",
            muted=True,
            is_solo=True,
            move_to_index=1,
        )
        assert result["success"] is True, result.get("error")
        assert first.mute is True
        assert first.is_solo is True
        # _TrackCollection has no move(): fallback rebuilds by name.
        assert [t.name for t in tracks] == ["Overlay", "Base"]
        assert result["context"]["animation"]["nla_track_count"] == 2

    def test_requires_a_change_and_rejects_bad_index(self):
        tracks = _TrackCollection()
        tracks.new().name = "Base"
        obj = _make_object("Cube", _animation_data(tracks=tracks))
        bpy = _bpy_ex(obj)
        assert _call("set_nla_track", bpy, object_name="Cube", track_name="Base")["success"] is False
        bad = _call("set_nla_track", bpy, object_name="Cube", track_name="Base", move_to_index=5)
        assert bad["success"] is False
        assert "invalid move_to_index" in bad["message"].lower()

    def test_reorder_preserves_strip_fields_and_refuses_actionless_strips(self):
        action = _ActionEx("Walk")
        tracks = _TrackCollection()
        first = tracks.new()
        first.name = "Base"
        first.mute = True
        first.strips.new("Walk Strip", 2.5, action)
        second = tracks.new()
        second.name = "Overlay"
        second.strips.new("Overlay Strip", 1.0, action)
        obj = _make_object("Cube", _animation_data(tracks=tracks))
        bpy = _bpy_ex(obj)

        result = _call("set_nla_track", bpy, object_name="Cube", track_name="Base", move_to_index=1)
        assert result["success"] is True, result.get("error")
        assert [t.name for t in tracks] == ["Overlay", "Base"]
        rebuilt = tracks.get("Base")
        assert rebuilt.mute is True
        assert rebuilt.strips[0].name == "Walk Strip"
        assert rebuilt.strips[0].frame_start == 2.5
        assert rebuilt.strips[0].action is action

        # A TRANSITION/META/SOUND strip has no Action and cannot be rebuilt.
        del rebuilt.strips[0].action
        refused = _call("set_nla_track", bpy, object_name="Cube", track_name="Base", is_solo=True, move_to_index=0)
        assert refused["success"] is False
        assert "no action" in refused["message"].lower()
        assert rebuilt.is_solo is False
        assert [t.name for t in tracks] == ["Overlay", "Base"]

    def test_prevalidates_before_mutating_flags_refuses_strip_fcurves_and_rolls_back_on_error(self):
        action = _ActionEx("Walk")
        tracks = _TrackCollection()
        base = tracks.new()
        base.name = "Base"
        s1 = base.strips.new("First", 1.0, action)
        s1.action_frame_start = 2.0
        s1.action_frame_end = 12.0
        s1.repeat = 2.0
        s1.scale = 0.07
        s1.frame_start = 1.0
        s1.frame_end = 2.4
        s2 = base.strips.new("Second", 2.5, action)
        s2.frame_start = 2.5
        s2.frame_end = 4.0
        overlay = tracks.new()
        overlay.name = "Overlay"
        overlay.strips.new("Top", 1.0, action)
        obj = _make_object("Cube", _animation_data(tracks=tracks))
        bpy = _bpy_ex(obj)

        bad_idx = _call("set_nla_track", bpy, object_name="Cube", track_name="Base", muted=True, move_to_index=9)
        assert bad_idx["success"] is False
        assert base.mute is False

        # Strip-owned F-curves cannot be recreated via strips.new; refuse upfront.
        s1.fcurves = [_FcurveEx("influence", 0, [1, 2])]
        refused_anim = _call(
            "set_nla_track", bpy, object_name="Cube", track_name="Base", muted=True, is_solo=True, move_to_index=1
        )
        assert refused_anim["success"] is False
        assert "strip-owned" in refused_anim["message"].lower()
        assert base.mute is False
        assert base.is_solo is False
        assert [t.name for t in tracks] == ["Base", "Overlay"]
        s1.fcurves = []

        # Mid-rebuild failure rolls back the entire original NLA stack and flags.
        real_new = tracks.new
        calls = [0]

        def _flaky_new():
            calls[0] += 1
            created = real_new()
            if calls[0] == 2:
                real_strip_new = created.strips.new

                def _boom(name, start, act):
                    if name == "Second":
                        raise RuntimeError("Simulated strip overlap")
                    return real_strip_new(name, start, act)

                created.strips.new = _boom
            return created

        tracks.new = _flaky_new
        rolled_back = _call("set_nla_track", bpy, object_name="Cube", track_name="Base", muted=True, move_to_index=1)
        tracks.new = real_new
        assert rolled_back["success"] is False
        assert [t.name for t in tracks] == ["Base", "Overlay"]
        restored_base = tracks.get("Base")
        assert restored_base.mute is False
        assert [st.name for st in restored_base.strips] == ["First", "Second"]
        assert restored_base.strips[0].frame_start == 1.0
        assert restored_base.strips[0].frame_end == 2.4
        assert restored_base.strips[1].frame_start == 2.5
        assert restored_base.strips[1].frame_end == 4.0

        # Normal rebuild preserves tightly adjacent float strips and custom names.
        reordered = _call("set_nla_track", bpy, object_name="Cube", track_name="Base", muted=True, move_to_index=1)
        assert reordered["success"] is True, reordered.get("error")
        assert [t.name for t in tracks] == ["Overlay", "Base"]
        rebuilt_base = tracks.get("Base")
        assert rebuilt_base.mute is True
        assert [(st.name, st.frame_start, st.frame_end) for st in rebuilt_base.strips] == [
            ("First", 1.0, 2.4),
            ("Second", 2.5, 4.0),
        ]
        assert rebuilt_base.strips[0].scale == 0.07
        assert rebuilt_base.strips[0].repeat == 2.0


class TestManageAnimationData:
    def test_clear_detaches_without_deleting_actions(self):
        action = _ActionEx("Walk", users=2)
        tracks = _TrackCollection()
        tracks.new().name = "Base"
        obj = _make_object("Cube", _animation_data(action=action, tracks=tracks))
        bpy = _bpy_ex(obj, actions=[action])

        result = _call("manage_animation_data", bpy, object_name="Cube", operation="clear")
        assert result["success"] is True, result.get("error")
        assert obj.animation_data.action is None
        assert len(obj.animation_data.nla_tracks) == 0
        assert result["context"]["detached_action"] == "Walk"
        assert bpy.data.actions.get("Walk") is action
        assert result["context"]["remaining_actions"][0]["users"] == 2

    def test_create_is_idempotent(self):
        obj = _make_object("Cube", None)
        created = []

        def _create():
            data = _animation_data()
            obj.animation_data = data
            created.append(1)
            return data

        obj.animation_data_create = _create
        bpy = _bpy_ex(obj)
        first = _call("manage_animation_data", bpy, object_name="Cube", operation="create")
        assert first["success"] is True and first["context"]["created"] is True
        second = _call("manage_animation_data", bpy, object_name="Cube", operation="create")
        assert second["success"] is True and second["context"]["created"] is False
        assert len(created) == 1


class TestInspectAnimationDependencies:
    def test_reports_markers_frame_range_and_action_users(self):
        action = _ActionEx("Walk", users=1)
        obj = _make_object(
            "Cube",
            _animation_data(
                action=action,
                drivers=[
                    SimpleNamespace(data_path="location", array_index=0, driver=SimpleNamespace(expression="frame"))
                ],
            ),
        )
        bpy = _bpy_ex(
            obj,
            actions=[action],
            markers=[
                SimpleNamespace(name="End", frame=90, camera=None),
                SimpleNamespace(name="Start", frame=10, camera=None),
            ],
        )

        result = _call("inspect_animation_dependencies", bpy, object_name="Cube")
        assert result["success"] is True, result.get("error")
        assert result["context"]["frame_start"] == 1
        assert result["context"]["frame_end"] == 100
        assert [m["name"] for m in result["context"]["markers"]] == ["Start", "End"]
        assert result["context"]["action_users"][0]["owners"] == ["objects:Cube"]
        assert result["context"]["drivers"][0]["expression"] == "frame"


class TestRetimeAnimation:
    def test_retimes_only_keys_in_range_and_returns_readback(self):
        curve = _FcurveEx("location", 0, [1, 5, 10, 20])
        action = _ActionEx("Walk", [curve])
        obj = _make_object("Cube", _animation_data(action=action))
        bpy = _bpy_ex(obj, actions=[action])

        result = _call(
            "retime_animation",
            bpy,
            object_name="Cube",
            frame_start=1,
            frame_end=10,
            scale=2.0,
            offset=0.0,
        )
        assert result["success"] is True, result.get("error")
        assert result["context"]["changed_count"] == 3
        assert [point.co.x for point in curve.keyframe_points] == [1.0, 9.0, 19.0, 20.0]
        assert result["context"]["readback"][-1]["frame"] == 19.0

    def test_layered_action_retime(self):
        curve = _FcurveEx("location", 0, [1, 5])
        action = _LayeredAction("Layered", slot_handles=(1,), fcurves_by_handle={1: [curve]})
        data = _animation_data(action=action)
        data.action_slot = action.slots[0]
        obj = _make_object("Cube", data)
        bpy = _bpy_ex(obj, actions=[action])

        result = _call(
            "retime_animation",
            bpy,
            object_name="Cube",
            frame_start=1,
            frame_end=5,
            scale=1.0,
            offset=10.0,
        )
        assert result["success"] is True, result.get("error")
        assert [point.co.x for point in curve.keyframe_points] == [11.0, 15.0]

    def test_shared_layered_action_retimes_only_assigned_slot_by_default(self):
        c1_curve = _FcurveEx("location", 0, [1, 5])
        c2_curve = _FcurveEx("location", 0, [1, 5])
        shared = _LayeredAction(
            "Shared",
            slot_handles=(1, 2),
            fcurves_by_handle={1: [c1_curve], 2: [c2_curve]},
        )
        shared.is_action_layered = True
        shared.fcurves = [c1_curve]
        d1 = _animation_data(action=shared)
        d1.action_slot = shared.slots[0]
        d2 = _animation_data(action=shared)
        d2.action_slot = shared.slots[1]
        cube1 = _make_object("Cube1", d1)
        cube2 = _make_object("Cube2", d2)
        bpy = _bpy_ex(cube1, cube2, actions=[shared])

        scoped = _call(
            "retime_animation",
            bpy,
            object_name="Cube1",
            frame_start=1,
            frame_end=5,
            scale=1.0,
            offset=10.0,
        )
        assert scoped["success"] is True, scoped.get("error")
        assert scoped["context"]["changed_count"] == 2
        assert [p.co.x for p in c1_curve.keyframe_points] == [11.0, 15.0]
        assert [p.co.x for p in c2_curve.keyframe_points] == [1.0, 5.0]

        explicit = _call(
            "retime_animation",
            bpy,
            object_name="Cube1",
            action_name="Shared",
            frame_start=1,
            frame_end=5,
            scale=1.0,
            offset=20.0,
        )
        assert explicit["success"] is True, explicit.get("error")
        assert explicit["context"]["changed_count"] == 2
        assert [p.co.x for p in c1_curve.keyframe_points] == [11.0, 15.0]
        assert [p.co.x for p in c2_curve.keyframe_points] == [21.0, 25.0]

    def test_rejects_keyframe_collision_and_reads_back_after_update_resorts(self):
        curve = _FcurveEx("location", 0, [1.0, 10.0])

        def _sorting_update():
            # Real Blender's FCurve.update() sorts BezTriple coordinates in place.
            coords = sorted((p.co.x, p.co.y) for p in curve.keyframe_points)
            for pt, (fx, fy) in zip(curve.keyframe_points, coords):
                pt.co.x = fx
                pt.co.y = fy

        curve.update = _sorting_update
        action = _ActionEx("Walk", [curve])
        obj = _make_object("Cube", _animation_data(action=action))
        bpy = _bpy_ex(obj, actions=[action])

        collided = _call(
            "retime_animation",
            bpy,
            object_name="Cube",
            frame_start=1,
            frame_end=1,
            scale=1.0,
            offset=9.0,
        )
        assert collided["success"] is False
        assert "collision" in collided["message"].lower()
        assert [p.co.x for p in curve.keyframe_points] == [1.0, 10.0]

        moved_past = _call(
            "retime_animation",
            bpy,
            object_name="Cube",
            frame_start=1,
            frame_end=1,
            scale=1.0,
            offset=14.0,
        )
        assert moved_past["success"] is True, moved_past.get("error")
        assert [p.co.x for p in curve.keyframe_points] == [10.0, 15.0]
        assert moved_past["context"]["readback"] == [{"data_path": "location", "array_index": 0, "frame": 15.0}]

    def test_large_baked_curve_retime_is_sublinear_scan_free(self):
        curve = _FcurveEx("location", 0, [float(i) for i in range(1, 5001)])
        action = _ActionEx("DenseBake", [curve])
        obj = _make_object("Cube", _animation_data(action=action))
        bpy = _bpy_ex(obj, actions=[action])

        collided = _call(
            "retime_animation",
            bpy,
            object_name="Cube",
            frame_start=1,
            frame_end=2500,
            scale=1.0,
            offset=2500.0,
        )
        assert collided["success"] is False
        assert "collision" in collided["message"].lower()

        retimed = _call(
            "retime_animation",
            bpy,
            object_name="Cube",
            frame_start=1,
            frame_end=4000,
            scale=1.0,
            offset=0.25,
        )
        assert retimed["success"] is True, retimed.get("error")
        assert retimed["context"]["changed_count"] == 4000
        assert retimed["context"]["readback"][0]["frame"] == 1.25
        assert retimed["context"]["readback"][-1]["frame"] == 4000.25

    def test_rejects_invalid_bounds(self):
        obj = _make_object("Cube", _animation_data())
        bpy = _bpy_ex(obj)
        for kwargs, needle in (
            ({"frame_start": 10, "frame_end": 1}, "frame range"),
            ({"frame_start": 1, "frame_end": 10, "scale": 0}, "scale"),
            ({"frame_start": 1, "frame_end": 10, "offset": 1e9}, "offset"),
        ):
            result = _call("retime_animation", bpy, object_name="Cube", **kwargs)
            assert result["success"] is False
            assert needle in result["message"].lower()


class TestExpandedToolContracts:
    EXPECTED = {
        "manage_animation_action",
        "inspect_animation_fcurves",
        "set_action_fcurve_modifier",
        "set_nla_track",
        "manage_animation_data",
        "inspect_animation_dependencies",
        "retime_animation",
    }

    def test_tools_yaml_matches_implementation(self):
        doc = yaml.safe_load(Path(ANIMATION_PATH).read_text(encoding="utf-8"))
        tools = {tool["name"]: tool for tool in doc["tools"]}
        assert self.EXPECTED.issubset(tools)
        for name in self.EXPECTED:
            tool = tools[name]
            assert tool["execution"] == "sync", name
            assert tool["affinity"] == "main", name
            assert (Path("src/dcc_mcp_blender/skills") / SKILL / tool["source_file"]).is_file()
            assert tool["read_only"] is tool["annotations"]["read_only_hint"], name
            assert tool["destructive"] is tool["annotations"]["destructive_hint"], name

    def test_read_only_and_destructive_flags(self):
        doc = yaml.safe_load(Path(ANIMATION_PATH).read_text(encoding="utf-8"))
        tools = {tool["name"]: tool for tool in doc["tools"]}
        for name in ("inspect_animation_fcurves", "inspect_animation_dependencies"):
            assert tools[name]["read_only"] is True
            assert tools[name]["destructive"] is False
        assert tools["manage_animation_data"]["destructive"] is True
        assert tools["manage_animation_action"]["destructive"] is True
        for name in self.EXPECTED - {
            "inspect_animation_fcurves",
            "inspect_animation_dependencies",
            "manage_animation_data",
            "manage_animation_action",
        }:
            assert tools[name]["read_only"] is False
            assert tools[name]["destructive"] is False
