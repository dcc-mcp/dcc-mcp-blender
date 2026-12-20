"""Guarded scene selection through the two existing skill entry points, without Blender."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from jsonschema import Draft202012Validator

from dcc_mcp_blender import _guarded_selection as guard
from dcc_mcp_blender import _scene_ops
from tests.conftest import load_and_call

LIST = "blender-scene/scripts/list_objects.py"
SET = "blender-objects/scripts/set_selection.py"


class Object:
    type = "MESH"
    mode = "OBJECT"
    hide_select = False
    hide_viewport = False
    location = (0, 0, 0)

    def __init__(self, uid, name):
        self.session_uid = uid
        self.name = name

    def select_get(self, *, view_layer):
        return self.session_uid in view_layer.selected

    def select_set(self, state, *, view_layer):
        view_layer.writes.append((self.name, state))
        if state:
            view_layer.selected.add(self.session_uid)
        else:
            view_layer.selected.discard(self.session_uid)

    def visible_get(self, *, view_layer):
        return not self.hide_viewport


class LayerObjects(list):
    active = None


@pytest.fixture
def host():
    old, target, other = Object(1, "Old"), Object(2, "Target"), Object(3, "Other")
    scene = SimpleNamespace(name="Scene", session_uid=20, objects=[old, target, other])
    # The view layer and scene can expose different RNA wrappers for the same ID.
    objects = LayerObjects([old, Object(2, "Target"), other])
    objects.active = old
    layer = SimpleNamespace(name="Layer", as_pointer=lambda: 31, objects=objects, selected={1, 3}, writes=[])
    context = SimpleNamespace(
        scene=scene, view_layer=layer, mode="OBJECT", selectable_objects=list(objects), selected_objects=[target]
    )
    return SimpleNamespace(context=context)


def rows(host, **kwargs):
    result = load_and_call(LIST, host, outliner=True, **kwargs)
    assert result["success"]
    assert result["context"]["count"] == len(result["context"]["objects"])
    return result["context"]["objects"]


def choose(host, ref, names=None, mode="replace"):
    return load_and_call(
        SET, host, object_names=["Target"] if names is None else names, mode=mode, expected_selection_ref=ref
    )


def test_outliner_reads_only_the_scene_prefix_and_native_layer_state(host):
    def limited():
        yield from original
        yield from (Object(i, str(i)) for i in range(4, 81))
        raise AssertionError("Read past the first 80 scene objects")

    original = host.context.scene.objects
    host.context.scene.objects = limited()
    result = rows(host)
    assert len(result) == 80
    assert [row["selected"] for row in result[:3]] == [True, False, True]
    assert all(set(row) == {"name", "type", "in_current_scene", "selected", "selection_ref"} for row in result)
    assert all(row["in_current_scene"] and re.fullmatch("[0-9a-f]{64}", row["selection_ref"]) for row in result)
    assert len({row["selection_ref"] for row in result}) == 80
    host.context.scene.objects = limited()
    assert rows(host, object_type="light") == []
    assert host.context.view_layer.writes == []


def test_ordinary_listing_remains_file_wide_and_uses_context_selection(host):
    file_objects = host.context.scene.objects + [Object(i, str(i)) for i in range(4, 83)]
    host.data = SimpleNamespace(objects=file_objects)
    default = load_and_call(LIST, host)
    assert default == load_and_call(LIST, host, outliner=False)
    assert default["context"]["count"] == 82
    result = default["context"]["objects"]
    assert result[1]["selected"] is True and result[-1]["in_current_scene"] is False
    assert all("selection_ref" not in row and "location" in row and "visible" in row for row in result)
    assert not load_and_call(LIST, host, outliner="false")["success"]


def test_reference_survives_skill_reload_and_selection_changes(host):
    ref = rows(host)[1]["selection_ref"]
    assert ref == rows(host, object_type="mesh")[1]["selection_ref"]
    result = choose(host, ref)
    assert result["success"]
    assert result["context"] == {
        "mode": "replace",
        "requested": ["Target"],
        "selected": ["Target"],
        "active_object": "Target",
        "count": 1,
    }
    layer = host.context.view_layer
    assert layer.selected == {2} and layer.objects.active.session_uid == 2
    writes = list(layer.writes)
    assert rows(host)[1]["selection_ref"] == ref
    assert choose(host, ref)["success"] and layer.writes == writes


def reject_without_writes(host, ref, name="Target"):
    layer = host.context.view_layer
    assert not choose(host, ref, [name])["success"]
    assert layer.writes == [] and layer.selected == {1, 3} and layer.objects.active is host.context.scene.objects[0]


@pytest.mark.parametrize(
    "attribute,value",
    [
        ("os", SimpleNamespace(getpid=lambda: -1)),
        ("_SESSION_KEY", b"new test session"),
        ("threading", SimpleNamespace(current_thread=object, main_thread=object)),
    ],
)
def test_reference_requires_current_process_session_and_operation_thread(host, monkeypatch, attribute, value):
    ref = rows(host)[1]["selection_ref"]
    monkeypatch.setattr(guard, attribute, value)
    reject_without_writes(host, ref)


@pytest.mark.parametrize(
    "owner,attribute,value",
    [
        ("scene", "session_uid", 21),
        ("scene", "name", "Renamed"),
        ("layer", "as_pointer", lambda: 32),
        ("layer", "name", "Renamed"),
        ("target", "hide_viewport", True),
        ("target", "hide_select", True),
        ("target", "mode", "EDIT"),
        ("previous", "hide_select", True),
        ("context", "mode", "EDIT_MESH"),
    ],
)
def test_changed_context_or_locked_selection_is_rejected(host, owner, attribute, value):
    ctx = host.context
    ref = rows(host)[1]["selection_ref"]
    owners = dict(
        context=ctx, scene=ctx.scene, layer=ctx.view_layer, target=ctx.scene.objects[1], previous=ctx.scene.objects[0]
    )
    setattr(owners[owner], attribute, value)
    reject_without_writes(host, ref)


def test_renaming_or_replacing_the_named_object_invalidates_the_original_row(host):
    ctx = host.context
    ref = rows(host)[1]["selection_ref"]
    ctx.scene.objects[1].name = ctx.view_layer.objects[1].name = "Renamed"
    reject_without_writes(host, ref, "Renamed")
    ctx.scene.objects[1] = ctx.view_layer.objects[1] = ctx.selectable_objects[1] = Object(7, "Target")
    reject_without_writes(host, ref)


@pytest.mark.parametrize("index", [0, 1])
def test_collection_selection_locks_cover_previous_and_new_objects(host, index):
    ref = rows(host)[1]["selection_ref"]
    host.context.selectable_objects.pop(index)
    reject_without_writes(host, ref)


def test_excluded_object_or_different_id_in_view_layer_is_rejected(host):
    ref = rows(host)[1]["selection_ref"]
    layer_objects = host.context.view_layer.objects
    layer_objects.pop(1)
    reject_without_writes(host, ref)
    layer_objects.append(Object(7, "Target"))
    reject_without_writes(host, ref)


@pytest.mark.parametrize("collection", ["scene", "view_layer"])
def test_duplicate_name_beyond_the_outliner_limit_is_still_ambiguous(host, collection):
    ref = rows(host)[1]["selection_ref"]
    objects = getattr(host.context, collection).objects
    objects.extend(Object(i, str(i)) for i in range(4, 81))
    objects.append(Object(81, "Target"))
    reject_without_writes(host, ref)


@pytest.mark.parametrize("bad", [None, False, 1, "", "a" * 63, "A" * 64, "0" * 64 + "\n", "z" * 64])
def test_present_invalid_reference_never_falls_back_to_ordinary_selection(host, bad):
    assert not choose(host, bad)["success"]
    assert host.context.view_layer.writes == []


@pytest.mark.parametrize("failure", ["ignored_target", "ignored_clear", "raise_after_clear", "active", "readback"])
@pytest.mark.parametrize("empty_active", [False, True])
def test_failed_mutation_restores_every_selection_bit_and_active_slot(host, failure, empty_active, monkeypatch):
    ctx = host.context
    layer = ctx.view_layer
    old, target, other = ctx.scene.objects
    layer.objects.active = None if empty_active else old
    active = layer.objects.active
    ref = rows(host)[1]["selection_ref"]
    if failure == "ignored_target":
        target.select_set = lambda *args, **kwargs: None
    elif failure == "ignored_clear":
        other.select_set = lambda *args, **kwargs: None
    elif failure == "raise_after_clear":

        def raise_after_clear(state, *, view_layer):
            Object.select_set(other, state, view_layer=view_layer)
            if not state:
                raise RuntimeError("private diagnostic")

        other.select_set = raise_after_clear
    elif failure == "active":
        monkeypatch.setattr(LayerObjects, "active", property(lambda self: active, lambda self, value: None))
    elif failure == "readback":
        target.visible_get = lambda *, view_layer: not view_layer.writes
    result = choose(host, ref)
    assert not result["success"] and "private diagnostic" not in json.dumps(result)
    assert layer.selected == {1, 3} and layer.objects.active is active


def test_missing_identity_or_native_selection_is_never_guessed(host):
    target = host.context.scene.objects[1]
    target.session_uid = 0
    assert not load_and_call(LIST, host, outliner=True)["success"]
    target.session_uid = 2
    target.select_get = lambda **kwargs: None
    assert not load_and_call(LIST, host, outliner=True)["success"]


def test_schemas_describe_both_entry_points_and_guard_constraints(host):
    def tool(script):
        root = Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_blender" / "skills"
        doc = yaml.safe_load((root / script.split("/")[0] / "tools.yaml").read_text(encoding="utf-8"))
        entry = next(item for item in doc["tools"] if item["name"] == Path(script).stem)
        assert entry["affinity"] == "main" and entry["enforce_thread_affinity"] is True
        for key in ["input_schema", "output_schema"]:
            Draft202012Validator.check_schema(entry[key])
        return Draft202012Validator(entry["input_schema"]), Draft202012Validator(entry["output_schema"])

    inputs, outputs = tool(LIST)
    assert inputs.schema["properties"]["outliner"]["default"] is False
    assert inputs.is_valid({}) and not inputs.is_valid({"outliner": 1})
    listed = load_and_call(LIST, host, outliner=True)
    outputs.validate(listed)
    assert not outputs.is_valid({"success": True, "context": {"objects": listed["context"]["objects"] * 27}})
    assert outputs.is_valid({"success": True, "context": {"objects": [{"name": "Legacy", "type": "LIGHT"}] * 81}})
    ref = listed["context"]["objects"][1]["selection_ref"]
    inputs, outputs = tool(SET)
    valid = {"object_names": ["Target"], "expected_selection_ref": ref}
    inputs.validate(valid)
    assert inputs.is_valid({"object_names": ["Target", "Old"], "mode": "add"})
    for invalid in [{"mode": "add"}, {"object_names": ["Target", "Old"]}, {"expected_selection_ref": None}]:
        payload = {**valid, **invalid}
        assert not inputs.is_valid(payload)
        result = load_and_call(SET, host, **payload)
        assert not result["success"] and not host.context.view_layer.writes
        outputs.validate(result)
    outputs.validate(load_and_call(SET, host, **valid))


def test_rollback_does_not_require_a_working_selection_getter(host):
    layer = host.context.view_layer
    old = layer.objects[0]
    ref = rows(host)[1]["selection_ref"]

    def interrupted_read(*, view_layer):
        if old.session_uid not in view_layer.selected:
            raise RuntimeError("Temporarily unreadable selection")
        return True

    old.select_get = interrupted_read
    result = choose(host, ref)
    assert not result["success"]
    assert layer.selected == {1, 3} and layer.objects.active is old
    assert result["message"] == "Guarded selection rejected"


def test_active_setter_raising_after_write_is_reconciled(host, monkeypatch):
    layer = host.context.view_layer
    original = layer.objects.active
    ref = rows(host)[1]["selection_ref"]

    def set_active(objects, value):
        objects.current = value
        raise RuntimeError("post-write failure")

    layer.objects.current = original
    monkeypatch.setattr(LayerObjects, "active", property(lambda objects: objects.current, set_active))
    result = choose(host, ref)
    assert not result["success"] and result["message"] == "Guarded selection rejected"
    assert layer.selected == {1, 3} and layer.objects.active is original


def test_result_failure_rolls_back_the_verified_change(host, monkeypatch):
    ref = rows(host)[1]["selection_ref"]
    layer = host.context.view_layer
    active = layer.objects.active

    def unavailable(*args, **kwargs):
        raise RuntimeError("receipt unavailable")

    monkeypatch.setattr(_scene_ops, "skill_success", unavailable)
    assert not choose(host, ref)["success"]
    assert layer.writes and layer.selected == {1, 3} and layer.objects.active is active


def test_reference_cannot_be_reused_for_a_different_row(host):
    ref = rows(host)[1]["selection_ref"]
    assert not choose(host, ref, ["Other"])["success"]
    altered = ("1" if ref[0] == "0" else "0") + ref[1:]
    assert not choose(host, altered)["success"]
    assert not host.context.view_layer.writes


@pytest.mark.parametrize(
    "mode, initial, final", [("add", False, True), ("remove", True, False), ("toggle", True, False)]
)
def test_unreferenced_selection_preserves_ordinary_modes(host, mode, initial, final):
    obj = SimpleNamespace(name="Target", selected=initial)
    obj.select_get = lambda: obj.selected
    obj.select_set = lambda value: setattr(obj, "selected", value)
    host.data = SimpleNamespace(objects={"Target": obj})
    host.context.selected_objects = [obj] if final else []
    result = load_and_call(SET, host, object_names=["Target"], mode=mode)
    assert result["success"] and obj.selected is final
    assert result["context"]["active_object"] == obj.name


def test_excluded_rows_are_listed_with_the_layer_bit_even_if_context_is_stale(host):
    ctx = host.context
    ctx.view_layer.objects.pop(1)
    row = rows(host)[1]
    assert row["name"] == "Target" and row["selected"] is False
    reject_without_writes(host, row["selection_ref"])


def test_unavailable_rollback_evidence_is_reported_even_when_the_bits_were_restored(host):
    layer = host.context.view_layer
    active = layer.objects.active
    ref = rows(host)[1]["selection_ref"]

    def unreadable_after_first_write(*, view_layer):
        if view_layer.writes:
            raise RuntimeError("readback unavailable")
        return True

    active.select_get = unreadable_after_first_write
    result = choose(host, ref)
    assert not result["success"] and result["message"] == "Selection restoration unverified"
    assert layer.selected == {1, 3} and layer.objects.active is active
