from types import SimpleNamespace

from tests.conftest import load_and_call, make_mock_bpy


def test_frame_selected_rejects_changed_selection_before_view_write():
    bpy = make_mock_bpy()
    target = SimpleNamespace(
        name="Cube",
        hide_viewport=False,
        hide_select=False,
        select_get=lambda: True,
        visible_get=lambda **_: True,
        matrix_world=SimpleNamespace(),
    )
    bpy.context.mode = "OBJECT"
    bpy.context.view_layer.objects.get.return_value = target
    bpy.context.view_layer.objects.active = None
    result = load_and_call(
        "blender-objects/scripts/frame_selected.py",
        bpy,
        object_name="Cube",
        expected_selection_ref="a" * 64,
    )
    assert not result["success"]
    assert result["message"] == "Viewport framing rejected"


def test_frame_selected_requires_exact_reference():
    bpy = make_mock_bpy()
    result = load_and_call(
        "blender-objects/scripts/frame_selected.py",
        bpy,
        object_name="Cube",
        expected_selection_ref="bad",
    )
    assert not result["success"]
    assert result["message"] == "Invalid selection_ref"
