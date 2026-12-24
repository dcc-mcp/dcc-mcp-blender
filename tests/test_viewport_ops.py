"""Guarded viewport framing tests without Blender.

Exercises the exact selection_ref contract from list_objects(outliner=True),
active 3D View selection, clip range validation, and viewport readback.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml
from jsonschema import Draft202012Validator

from tests.conftest import load_and_call, load_skill_script

FRAME = "blender-objects/scripts/frame_selected.py"


class ViewVector:
    """Minimal mathutils.Vector replacement for bounding-box arithmetic."""

    def __init__(self, values=(0.0, 0.0, 0.0)):
        self.values = [float(value) for value in values]

    def __add__(self, other):
        return ViewVector([a + b for a, b in zip(self.values, other.values)])

    def __sub__(self, other):
        return ViewVector([a - b for a, b in zip(self.values, other.values)])

    def __truediv__(self, divisor):
        return ViewVector([value / divisor for value in self.values])

    def __iter__(self):
        return iter(self.values)

    @property
    def length(self):
        return sum(value * value for value in self.values) ** 0.5

    def copy(self):
        return ViewVector(self.values)

    def __matmul__(self, other):
        raise NotImplementedError("Matrix multiplication must be provided by the fixture")


class Translation:
    def __init__(self, values=(0.0, 0.0, 0.0)):
        self.values = list(values)

    def __matmul__(self, vector):
        return ViewVector([a + b for a, b in zip(self.values, vector.values)])

    @property
    def translation(self):
        return ViewVector(self.values)


class Object:
    type = "MESH"
    mode = "OBJECT"
    hide_select = False
    hide_viewport = False

    def __init__(self, uid, name, center=(0.0, 0.0, 0.0), extent=1.0):
        self.session_uid = uid
        self.name = name
        # Blender reports local bounds. Only matrix_world applies the translation.
        self.bound_box = [(sx * extent, sy * extent, sz * extent) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
        self.matrix_world = Translation(center)

    def select_get(self, *, view_layer):
        return self.session_uid in view_layer.selected

    def select_set(self, state, *, view_layer):
        view_layer.writes.append((self.name, state))
        if state:
            view_layer.selected.add(self.session_uid)
        else:
            view_layer.selected.discard(self.session_uid)

    def visible_get(self, *, view_layer, viewport=None):
        return not self.hide_viewport


class LayerObjects(list):
    active = None


class View:
    def __init__(self, distance=10.0, perspective="PERSP"):
        self._location = ViewVector()
        self._distance = distance
        self.view_perspective = perspective

    @property
    def view_location(self):
        return self._location

    @view_location.setter
    def view_location(self, value):
        if not isinstance(value, ViewVector):
            raise TypeError("Expected a vector")
        self._location = value.copy()

    @property
    def view_distance(self):
        return self._distance

    @view_distance.setter
    def view_distance(self, value):
        self._distance = float(value)


class Space:
    def __init__(self):
        self.region_3d = View()
        self.region_quadviews = []
        self.lock_object = None
        self.lock_cursor = None
        self.lens = 50.0
        self.clip_start = 0.1
        self.clip_end = 1000.0


class Area:
    type = "VIEW_3D"

    def __init__(self, width=800, height=600, space=None, area_type="VIEW_3D"):
        self.type = area_type
        self.width = width
        self.height = height
        space = space or Space()
        self.spaces = SimpleNamespace(active=space)
        self.regions = [SimpleNamespace(type="WINDOW", width=width, height=height, tag_redraw=lambda: None)]


class FakeVectorModule:
    Vector = ViewVector


@pytest.fixture
def host(monkeypatch):
    old, target, other = Object(1, "Old"), Object(2, "Target", (0.0, 0.0, 5.0)), Object(3, "Other")
    scene = SimpleNamespace(name="Scene", session_uid=20, objects=[old, target, other])
    objects = LayerObjects([old, Object(2, "Target", (0.0, 0.0, 5.0)), other])
    objects.active = target
    layer = SimpleNamespace(
        name="Layer", as_pointer=lambda: 31, objects=objects, selected={2}, writes=[], lock_object=None
    )
    space = Space()
    active_area = Area(space=space)
    # A larger, inactive 3D View must never be written to.
    other_area = Area(1200, 900)
    screen = SimpleNamespace(areas=[active_area, other_area])
    context = SimpleNamespace(
        scene=scene,
        view_layer=layer,
        mode="OBJECT",
        selectable_objects=list(objects),
        selected_objects=[target],
        area=active_area,
        window=SimpleNamespace(screen=screen, scene=scene, view_layer=layer),
    )
    monkeypatch.setitem(sys.modules, "mathutils", FakeVectorModule)
    fixture = SimpleNamespace(
        context=context,
        space=space,
        active_area=active_area,
        other_area=other_area,
        target=target,
    )
    # Both skills run in one Blender interpreter. Replace only the two host
    # modules so the real scene guard is shared across the two entry points.
    monkeypatch.setitem(sys.modules, "bpy", fixture)
    return fixture


def reference(host, name="Target"):
    result = load_skill_script("blender-scene", "list_objects").main(outliner=True)
    assert result["success"]
    return next(row["selection_ref"] for row in result["context"]["objects"] if row["name"] == name)


def call(host, ref=None, name="Target"):
    return load_skill_script("blender-objects", "frame_selected").main(
        object_name=name, expected_selection_ref=reference(host) if ref is None else ref
    )


def test_frame_selected_requires_exact_reference():
    bpy = SimpleNamespace()
    result = load_and_call(FRAME, bpy, object_name="Cube", expected_selection_ref="bad")
    assert not result["success"]
    assert result["message"] == "Invalid selection_ref"
    result = load_and_call(FRAME, bpy, object_name=" ", expected_selection_ref="a" * 64)
    assert not result["success"]
    assert result["message"] == "Invalid object_name"


def test_frame_selected_frames_the_referenced_object_and_preserves_selection(host):
    ref = reference(host)
    result = call(host, ref)
    assert result["success"]
    assert result["message"] == "Viewport framed"
    ctx = result["context"]
    assert ctx["object_name"] == "Target" and ctx["framed"] is True
    post = result["postcondition"]
    assert post["method"] == "viewport_readback" and post["verified"] is True
    assert post["expected"] == {"object_name": "Target"}
    assert post["actual"]["object_name"] == "Target"
    assert post["actual"]["view_location"] == pytest.approx([0.0, 0.0, 5.0])
    assert post["actual"]["view_distance"] == pytest.approx(host.space.region_3d.view_distance)
    assert host.context.view_layer.selected == {2}
    assert host.context.view_layer.objects.active.session_uid == 2
    assert host.context.view_layer.writes == []
    assert host.space.region_3d.view_distance > 1.0
    assert host.other_area.spaces.active.region_3d.view_distance == 10.0
    assert host.other_area.spaces.active.region_3d.view_location.values == [0.0, 0.0, 0.0]


@pytest.mark.parametrize("change", ["ambiguous", "foreign", "missing_window", "other_scene", "other_layer"])
def test_frame_selected_requires_a_bound_viewport(host, change):
    ref = reference(host)
    context = host.context
    if change == "ambiguous":
        context.area = None
    elif change == "foreign":
        context.area = Area()
    elif change == "missing_window":
        context.window = None
    elif change == "other_scene":
        context.window.scene = SimpleNamespace(session_uid=99)
    else:
        context.window.view_layer = None
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing unavailable"
    assert host.space.region_3d.view_distance == 10.0
    assert host.other_area.spaces.active.region_3d.view_distance == 10.0
    assert host.context.view_layer.writes == []


def test_frame_selected_accepts_the_only_view_when_called_outside_a_view(host):
    ref = reference(host)
    host.context.area = None
    host.context.window.screen.areas = [host.active_area, Area(area_type="PROPERTIES")]
    assert call(host, ref)["success"]
    assert host.space.region_3d.view_location.values == [0.0, 0.0, 5.0]


def test_frame_selected_rejects_nonfinite_viewport_readback(host):
    ref = reference(host)
    view = host.space.region_3d
    with patch.object(
        type(view), "view_location", property(lambda self: ViewVector([0, 0, float("nan")]), lambda self, v: None)
    ):
        result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing unconfirmed"


def test_frame_selected_rejects_stale_or_mismatched_reference(host):
    ref = reference(host)
    before = host.space.region_3d.view_distance
    stale = ("0" if ref[0] == "1" else "1") + ref[1:]
    for bad in (stale, reference(host, "Old")):
        result = call(host, bad)
        assert not result["success"]
        assert result["message"] == "Stale object reference"
        assert host.space.region_3d.view_distance == before
    assert host.context.view_layer.writes == []


def test_frame_selected_rejects_changed_selection_before_view_write(host):
    ref = reference(host)
    host.context.view_layer.selected = {1, 2}
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing rejected"
    assert host.space.region_3d.view_distance == 10.0
    host.context.view_layer.selected = {2}
    host.context.view_layer.objects.active = host.context.scene.objects[0]
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing rejected"


def test_frame_selected_rejects_same_name_replacement_and_excluded_objects(host):
    ref = reference(host)
    host.context.scene.objects[1] = Object(9, "Target", (0.0, 0.0, 5.0))
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Stale object reference"
    host.context.scene.objects[1] = Object(2, "Target", (0.0, 0.0, 5.0))
    host.context.view_layer.objects.pop(1)
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing rejected"
    assert host.space.region_3d.view_distance == 10.0


def test_frame_selected_rejects_ambiguous_names_in_scene(host):
    ref = reference(host)
    host.context.scene.objects.append(Object(4, "Target"))
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing rejected"


@pytest.mark.parametrize(
    "owner,attribute,value",
    [
        ("context", "mode", "EDIT"),
        ("target", "hide_viewport", True),
        ("target", "hide_select", True),
        ("target", "mode", "EDIT"),
        ("space", "region_quadviews", [object()]),
        ("space", "lock_object", None),
        ("space", "lock_cursor", None),
        ("space", "region_3d", None),
    ],
)
def test_frame_selected_rejects_unavailable_context_or_view(host, owner, attribute, value):
    ref = reference(host)
    owners = dict(context=host.context, target=host.target, space=host.space)
    if attribute in ("lock_object", "lock_cursor"):
        value = host.target
    setattr(owners[owner], attribute, value)
    result = call(host, ref)
    assert not result["success"]
    assert host.space.region_3d is None or host.space.region_3d.view_distance == 10.0


def test_frame_selected_rejects_camera_perspective_and_missing_viewport_region(host):
    ref = reference(host)
    host.space.region_3d.view_perspective = "CAMERA"
    assert not call(host, ref)["success"]
    host.space.region_3d.view_perspective = "PERSP"
    host.active_area.regions = []
    assert not call(host, ref)["success"]


@pytest.mark.parametrize("attribute,value", [("clip_start", 100.0), ("clip_end", 1.0), ("clip_end", 0.0)])
def test_frame_selected_rejects_invalid_clip_range(host, attribute, value):
    ref = reference(host)
    setattr(host.space, attribute, value)
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing unavailable"
    assert host.space.region_3d.view_distance == 10.0


def test_frame_selected_rejects_object_outside_far_clip(host):
    ref = reference(host)
    host.space.clip_end = 1.0
    result = call(host, ref)
    assert not result["success"]
    assert result["error"] == "The object does not fit inside the active 3D View clip range."
    assert host.space.region_3d.view_distance == 10.0


def test_frame_selected_rejects_empty_bound_box_and_non_finite_bounds(host):
    ref = reference(host)
    host.target.bound_box = []
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing unavailable"
    assert result["error"] == "The object has no bounding box."
    host.target.bound_box = [(float("nan"), 0.0, 0.0)] * 8
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing unavailable"
    assert host.space.region_3d.view_distance == 10.0


def test_frame_selected_rejects_zero_radius_with_non_positive_view_distance(host):
    ref = reference(host)
    host.target.bound_box = [(0.0, 0.0, 5.0)] * 8
    host.space.region_3d.view_distance = 0.0
    result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing unavailable"
    host.space.region_3d.view_distance = 10.0
    assert call(host, ref)["success"]
    assert host.space.region_3d.view_distance == 10.0


def test_frame_selected_requires_confirmed_viewport_readback(host):
    ref = reference(host)
    host.target.bound_box = [(0.0, 0.0, 5.0)] * 8
    host.space.region_3d.view_distance = 0.0
    with patch.object(type(host.space.region_3d), "view_distance", property(lambda self: 0.0, lambda self, v: None)):
        result = call(host, ref)
    assert not result["success"]
    assert result["message"] == "Viewport framing unavailable"


def test_frame_selected_output_schema_matches_skill_success(host):
    root = Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_blender" / "skills"
    doc = yaml.safe_load((root / "blender-objects" / "tools.yaml").read_text(encoding="utf-8"))
    entry = next(item for item in doc["tools"] if item["name"] == "frame_selected")
    assert entry["affinity"] == "main" and entry["enforce_thread_affinity"] is True
    Draft202012Validator.check_schema(entry["input_schema"])
    Draft202012Validator.check_schema(entry["output_schema"])
    inputs = Draft202012Validator(entry["input_schema"])
    outputs = Draft202012Validator(entry["output_schema"])
    ref = reference(host)
    assert inputs.is_valid({"object_name": "Target", "expected_selection_ref": ref})
    assert not inputs.is_valid({"object_name": "Target", "expected_selection_ref": "short"})
    result = call(host, ref)
    outputs.validate(result)
    assert "outliner" in entry["description"]
