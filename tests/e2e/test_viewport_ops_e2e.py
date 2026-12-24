"""Native Blender E2E tests for the guarded viewport framing tool.

Run inside a Blender interpreter as described in ``tests/e2e/conftest.py``.
"""

from __future__ import annotations

import pytest

bpy = pytest.importorskip("bpy", reason="bpy not available — run inside Blender Python interpreter")

pytestmark = pytest.mark.e2e

from tests.e2e.conftest import load_skill  # noqa: E402

FRAME = "blender-objects/scripts/frame_selected.py"
LIST = "blender-scene/scripts/list_objects.py"


def _setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    target = bpy.context.active_object
    rows = {
        row["name"]: row
        for row in load_skill("blender-scene", "list_objects").list_objects(outliner=True)["context"]["objects"]
    }
    return target, rows[target.name]["selection_ref"]


def _view():
    area = next((item for item in bpy.context.window.screen.areas if item.type == "VIEW_3D"), None)
    if area is None:
        return None, None
    return area.spaces.active.region_3d, area.spaces.active


def test_frame_selected_updates_the_active_view_and_preserves_selection():
    target, ref = _setup()
    view, _ = _view()
    if view is None:
        pytest.skip("No VIEW_3D area in this background session")
    before = (view.view_location.copy(), view.view_distance)
    result = load_skill("blender-objects", "frame_selected").frame_selected(
        object_name=target.name, expected_selection_ref=ref
    )
    assert result["success"] is True
    assert result["context"] == {"object_name": target.name, "framed": True}
    post = result["postcondition"]
    assert post["verified"] is True and post["method"] == "viewport_readback"
    assert post["actual"]["view_distance"] == pytest.approx(view.view_distance)
    assert view.view_distance != before[1]
    assert bpy.context.selected_objects == [target]
    assert bpy.context.view_layer.objects.active == target


def test_frame_selected_rejects_stale_reference_without_view_write():
    target, ref = _setup()
    view, _ = _view()
    if view is None:
        pytest.skip("No VIEW_3D area in this background session")
    before = (view.view_location.copy(), view.view_distance)
    stale = ("0" if ref[0] == "1" else "1") + ref[1:]
    result = load_skill("blender-objects", "frame_selected").frame_selected(
        object_name=target.name, expected_selection_ref=stale
    )
    assert result["success"] is False
    assert result["message"] == "Stale object reference"
    assert list(view.view_location) == list(before[0])
    assert view.view_distance == before[1]
    assert bpy.context.selected_objects == [target]


def test_frame_selected_rejects_a_same_name_replacement():
    target, ref = _setup()
    view, _ = _view()
    if view is None:
        pytest.skip("No VIEW_3D area in this background session")
    before = (view.view_location.copy(), view.view_distance)
    target.name = "Previous"
    replacement = bpy.data.objects.new("Cube", target.data)
    bpy.context.scene.collection.objects.link(replacement)
    bpy.context.view_layer.update()
    replacement.select_set(True)
    bpy.context.view_layer.objects.active = replacement
    target.select_set(False)
    result = load_skill("blender-objects", "frame_selected").frame_selected(
        object_name="Cube", expected_selection_ref=ref
    )
    assert result["success"] is False
    assert result["message"] == "Stale object reference"
    assert list(view.view_location) == list(before[0])
    assert view.view_distance == before[1]
    assert bpy.context.selected_objects == [replacement]


def test_frame_selected_rejects_object_beyond_clip_range():
    target, ref = _setup()
    _, space = _view()
    if space is None:
        pytest.skip("No VIEW_3D area in this background session")
    space.clip_end = 1.0
    result = load_skill("blender-objects", "frame_selected").frame_selected(
        object_name=target.name, expected_selection_ref=ref
    )
    assert result["success"] is False
    assert result["message"] == "Viewport framing unavailable"
    assert "clip range" in str(result["error"])
