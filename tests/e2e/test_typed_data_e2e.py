"""Real-Blender smoke coverage for typed curve, text, metaball, and volume skills."""

from __future__ import annotations

import json

import pytest

bpy = pytest.importorskip("bpy", reason="run inside the supported Blender interpreter")

from tests.e2e.conftest import load_skill  # noqa: E402

pytestmark = pytest.mark.e2e

BEZIER = {
    "type": "BEZIER",
    "cyclic": False,
    "points": [
        {"co": [0.0, 0.0, 0.0], "handle_left_type": "AUTO", "handle_right_type": "AUTO"},
        {"co": [1.0, 1.0, 0.0], "handle_left_type": "VECTOR", "handle_right_type": "VECTOR"},
        {"co": [2.0, 0.0, 0.0], "handle_left_type": "AUTO", "handle_right_type": "AUTO"},
    ],
}
NURBS = {
    "type": "NURBS",
    "order_u": 3,
    "endpoint_u": True,
    "radius_interpolation": "LINEAR",
    "points": [
        {"co": [0.0, 0.0, 0.0], "weight": 1.0, "radius": 0.5},
        {"co": [1.0, 1.0, 0.0], "weight": 2.0, "radius": 1.0},
        {"co": [2.0, 0.0, 0.0], "weight": 1.0, "radius": 0.5},
    ],
}
POLY = {
    "type": "POLY",
    "cyclic": True,
    "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
}


def _call(stem, **kwargs):
    result = load_skill("blender-typed-data", stem).main(**kwargs)
    assert result["success"] is True, result
    assert result["postcondition"]["verified"] is True
    json.dumps(result, allow_nan=False)
    return result["context"]


def _inspect(**kwargs):
    result = load_skill("blender-typed-data", "inspect_typed_data").main(**kwargs)
    assert result["success"] is True, result
    assert "postcondition" not in result
    json.dumps(result, allow_nan=False)
    return result["context"]


def _reject(stem, **kwargs):
    result = load_skill("blender-typed-data", stem).main(**kwargs)
    assert result["success"] is False, result
    return result


def _state():
    active = bpy.context.view_layer.objects.active
    return (
        tuple(sorted(obj.name for obj in bpy.context.selected_objects)),
        active.name if active is not None else None,
        bpy.context.scene.frame_current,
        bpy.context.mode,
    )


def _summary_fields(context, key):
    summary = context[key]
    obj = context["object"]
    assert obj["in_scene"] is True
    assert obj["name"] in bpy.data.objects
    assert obj["data_name"] == bpy.data.objects[obj["name"]].data.name
    assert obj["data_users"] >= 1
    assert isinstance(obj["collections"], list)
    assert isinstance(obj["matrix_world"], list) and len(obj["matrix_world"]) == 4
    return summary, obj


@pytest.fixture(autouse=True)
def _owned_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(location=(-4, 0, 0))
    bpy.context.active_object.name = "SelectionAnchor"
    bpy.context.scene.frame_set(11)
    yield
    bpy.ops.wm.read_factory_settings(use_empty=True)


def test_curve_families_bezier_nurbs_poly_and_bevel_taper_controls():
    selected = _state()
    created = _call(
        "create_curve",
        name="BezierArc",
        splines=[BEZIER],
        dimensions="3D",
        extrude=0.05,
        bevel_depth=0.02,
        bevel_resolution=2,
        fill_mode="FULL",
        resolution_u=16,
        twist_mode="Z_UP",
    )
    assert _state() == selected
    curve, obj = _summary_fields(created, "curve")
    assert obj["type"] == "CURVE" and obj["data_name"] == "BezierArc"
    assert curve["spline_count"] == 1 and curve["splines"][0]["type"] == "BEZIER"
    assert curve["splines"][0]["controls"][1]["handle_left_type"] == "VECTOR"
    assert curve["extrude"] == pytest.approx(0.05) and curve["bevel_depth"] == pytest.approx(0.02)
    assert curve["bevel_resolution"] == 2 and curve["fill_mode"] == "FULL"
    assert curve["resolution_u"] == 16 and curve["twist_mode"] == "Z_UP"
    assert created["unsupported_properties"] == []

    nurbs = _call("create_curve", name="NurbsArc", splines=[NURBS])
    assert _state() == selected
    nurbs_summary, _ = _summary_fields(nurbs, "curve")
    assert nurbs_summary["splines"][0]["order_u"] == 3
    assert nurbs_summary["splines"][0]["endpoint_u"] is True
    assert nurbs_summary["splines"][0]["radius_interpolation"] == "LINEAR"
    assert nurbs_summary["splines"][0]["controls"][1]["weight"] == pytest.approx(2.0)

    poly = _call("create_curve", name="PolyLoop", dimensions="2D", splines=[POLY])
    assert _state() == selected
    poly_summary, _ = _summary_fields(poly, "curve")
    assert poly_summary["dimensions"] == "2D" and poly_summary["splines"][0]["cyclic"] is True

    bevel = _call("create_curve", name="BevelProfile", splines=[{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}])
    taper = _call("create_curve", name="TaperProfile", splines=[{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}])
    updated = _call(
        "set_curve_properties",
        name="BezierArc",
        bevel_object=bevel["object"]["name"],
        taper_object=taper["object"]["name"],
        use_map_taper=True,
        bevel_depth=0.04,
    )
    assert _state() == selected
    updated_summary, _ = _summary_fields(updated, "curve")
    assert updated_summary["bevel_object"] == "BevelProfile"
    assert updated_summary["taper_object"] == "TaperProfile"
    assert updated_summary["bevel_depth"] == pytest.approx(0.04)
    if "use_map_taper" in updated["unsupported_properties"]:
        assert updated_summary["use_map_taper"] is None
    else:
        assert updated_summary["use_map_taper"] is True

    edited = _call(
        "edit_curve_splines",
        name="PolyLoop",
        splines=[{"type": "POLY", "cyclic": False, "points": [[0, 0, 0], [2, 1, 0]]}],
    )
    assert _state() == selected
    edited_summary, _ = _summary_fields(edited, "curve")
    assert edited_summary["splines"][0]["cyclic"] is False
    assert edited_summary["splines"][0]["point_count"] == 2

    inspected = _inspect(name="BezierArc")
    assert _state() == selected
    assert inspected["curve"]["spline_count"] == updated_summary["spline_count"]
    assert inspected["object"]["data_name"] == updated["object"]["data_name"]
    compact = _inspect(name="BezierArc", include_points=False)
    assert "controls" not in compact["curve"]["splines"][0]


def test_curve_invalid_inputs_leave_host_unchanged():
    selected = _state()
    _call("create_curve", name="ExistingCurve", splines=[POLY])
    before = _state()
    for kwargs in (
        {"name": "ExistingCurve", "splines": [POLY]},
        {"name": "Bad2D", "dimensions": "2D", "splines": [{"type": "POLY", "points": [[0, 0, 1], [1, 0, 0]]}]},
        {"name": "BadOrder", "splines": [{"type": "NURBS", "order_u": 4, "points": [[0, 0, 0], [1, 0, 0], [2, 0, 0]]}]},
        {"name": "BadCoord", "splines": [{"type": "POLY", "points": [[0, 0, 0], [float("nan"), 0, 0]]}]},
        {"name": "BadBevel", "splines": [POLY], "bevel_depth": -0.1},
    ):
        _reject("create_curve", **kwargs)
        assert _state() == before
    assert "Bad2D" not in bpy.data.objects and "Bad2D" not in bpy.data.curves
    assert len(bpy.data.objects["ExistingCurve"].data.splines) == 1
    assert selected == before


def test_text_body_font_alignment_extrude_bevel_and_conversion():
    selected = _state()
    created = _call(
        "create_text_data",
        name="Title",
        body="Typed\nTitle",
        size=0.5,
        align_x="CENTER",
        align_y="BOTTOM",
        extrude=0.02,
        bevel_depth=0.005,
        bevel_resolution=1,
        space_character=1.1,
    )
    assert _state() == selected
    text, obj = _summary_fields(created, "text")
    assert obj["type"] == "FONT"
    assert text["body"] == "Typed\nTitle" and text["size"] == pytest.approx(0.5)
    assert text["align_x"] == "CENTER" and text["align_y"] == "BOTTOM"
    assert text["extrude"] == pytest.approx(0.02) and text["bevel_depth"] == pytest.approx(0.005)
    assert text["font_filepath"] == "<builtin>" and text["font_library"] is None
    assert obj["dimensions"][0] > 0 and obj["dimensions"][1] > 0

    updated = _call("set_text_properties", name="Title", body="Updated", align_x="RIGHT", offset=0.05)
    assert _state() == selected
    updated_text, _ = _summary_fields(updated, "text")
    assert updated_text["body"] == "Updated" and updated_text["align_x"] == "RIGHT"
    assert updated_text["offset"] == pytest.approx(0.05)

    inspected = _inspect(name="Title")
    assert inspected["text"]["body"] == "Updated"
    assert inspected["object"]["data_name"] == updated["object"]["data_name"]

    converted = _call("convert_typed_data", name="Title", target="MESH")
    assert _state() == selected
    _, mesh_obj = _summary_fields(converted, "object"), converted["object"]
    assert mesh_obj["type"] == "MESH" and converted["previous_type"] == "FONT"
    assert converted["geometry"]["polygon_count"] > 0
    assert bpy.data.objects["Title"].type == "MESH"

    for kwargs in (
        {"name": "BadText", "body": "A\x00"},
        {"name": "BadText", "body": "A" * 4097},
        {"name": "BadText", "align_x": "JUSTIFY_ALL"},
        {"name": "BadText", "font_name": "MissingFont"},
    ):
        _reject("create_text_data", **kwargs)
    assert "BadText" not in bpy.data.objects and "BadText" not in bpy.data.curves


def test_metaball_elements_resolution_and_mesh_conversion():
    selected = _state()
    created = _call(
        "create_metaball",
        name="Blob",
        resolution=0.25,
        render_resolution=0.5,
        threshold=0.6,
        elements=[
            {"type": "BALL", "co": [0.0, 0.0, 0.0], "radius": 1.0},
            {
                "type": "ELLIPSOID",
                "co": [2.0, 0.0, 0.0],
                "size_x": 0.8,
                "size_y": 0.5,
                "size_z": 0.5,
                "use_negative": True,
            },
        ],
    )
    assert _state() == selected
    meta, obj = _summary_fields(created, "metaball")
    assert obj["type"] == "META" and obj["data_name"] == "Blob"
    assert meta["resolution"] == pytest.approx(0.25) and meta["threshold"] == pytest.approx(0.6)
    assert meta["element_count"] == 2
    assert meta["elements"][0]["type"] == "BALL" and meta["elements"][0]["radius"] == pytest.approx(1.0)
    assert meta["elements"][1]["type"] == "ELLIPSOID" and meta["elements"][1]["use_negative"] is True

    updated = _call("set_metaball_properties", name="Blob", resolution=0.5, update_method="FAST")
    assert _state() == selected
    updated_meta, _ = _summary_fields(updated, "metaball")
    assert updated_meta["resolution"] == pytest.approx(0.5)
    assert updated_meta["update_method"] == "FAST"

    edited = _call(
        "edit_metaball_elements",
        name="Blob",
        elements=[{"type": "CUBE", "co": [1.0, 1.0, 1.0], "radius": 0.5, "stiffness": 2.0}],
    )
    assert _state() == selected
    edited_meta, _ = _summary_fields(edited, "metaball")
    assert edited_meta["element_count"] == 1 and edited_meta["elements"][0]["type"] == "CUBE"
    assert edited_meta["elements"][0]["stiffness"] == pytest.approx(2.0)

    inspected = _inspect(name="Blob")
    assert inspected["metaball"]["element_count"] == 1

    converted = _call("convert_typed_data", name="Blob", target="MESH")
    assert _state() == selected
    assert converted["object"]["type"] == "MESH" and converted["previous_type"] == "META"
    assert converted["geometry"]["vertex_count"] > 0
    assert bpy.data.objects["Blob"].type == "MESH"

    for kwargs in (
        {"name": "BadBlob", "elements": []},
        {"name": "BadBlob", "elements": [{"type": "TUBE", "co": [0, 0, 0]}]},
        {"name": "BadBlob", "elements": [{"type": "BALL", "co": [0, 0, 0], "radius": 0}]},
    ):
        _reject("create_metaball", **kwargs)
    assert "BadBlob" not in bpy.data.objects and "BadBlob" not in bpy.data.metaballs


def test_volume_openvdb_controls_grid_readback_and_safe_relink(tmp_path):
    selected = _state()
    created = _call(
        "create_volume",
        name="Cloud",
        filepath="//missing.vdb",
        is_sequence=True,
        frame_start=10,
        frame_duration=5,
        display_density=2.5,
        display_use_slice=True,
        display_slice_axis="X",
        display_slice_depth=0.25,
        display_wireframe_type="BOXES",
        render_step_size=0.5,
        render_precision="HALF",
    )
    assert _state() == selected
    volume, obj = _summary_fields(created, "volume")
    assert obj["type"] == "VOLUME" and obj["data_name"] == "Cloud"
    assert volume["filepath"] == "//missing.vdb" and volume["is_sequence"] is True
    assert volume["frame_start"] == 10 and volume["frame_duration"] == 5
    assert volume["display_density"] == pytest.approx(2.5)
    assert volume["display_use_slice"] is True and volume["display_slice_axis"] == "X"
    assert volume["display_slice_depth"] == pytest.approx(0.25)
    assert volume["display_wireframe_type"] == "BOXES"
    assert volume["render_step_size"] == pytest.approx(0.5) and volume["render_precision"] == "HALF"
    assert isinstance(volume["grids"], list) and volume["grid_count"] == len(volume["grids"])

    updated = _call("set_volume_properties", name="Cloud", display_density=3.0, render_precision="FULL")
    assert _state() == selected
    updated_volume, _ = _summary_fields(updated, "volume")
    assert updated_volume["display_density"] == pytest.approx(3.0)
    assert updated_volume["render_precision"] == "FULL"

    relink_failed = _reject("relink_volume", name="Cloud", filepath="//missing_relinked.vdb")
    assert _state() == selected
    assert "error" in relink_failed
    assert bpy.data.objects["Cloud"].data.filepath == "//missing.vdb"

    inspected = _inspect(name="Cloud", max_grids=5)
    assert inspected["volume"]["filepath"] == "//missing.vdb"
    assert inspected["volume"]["grids_truncated"] is False

    _reject("create_volume", name="BadVolume", display_density=-1)
    _reject("create_volume", name="BadVolume", render_space="INVALID")
    _reject("relink_volume", name="Cloud", filepath="")
    assert "BadVolume" not in bpy.data.objects and "BadVolume" not in bpy.data.volumes
    assert bpy.data.objects["Cloud"].data.filepath == "//missing.vdb"


def test_float32_large_coordinate_readback_and_creation_failure_cleanup():
    selected = _state()
    created = _call(
        "create_curve",
        name="LargeCurve",
        splines=[{"type": "POLY", "points": [[1000.1, 0.0, 0.0], [1000.2, 1.0, 0.0]]}],
    )
    assert _state() == selected
    assert created["curve"]["splines"][0]["controls"][0]["co"][0] == pytest.approx(1000.1, rel=1e-5)
    assert "LargeCurve" in bpy.data.objects and "LargeCurve" in bpy.data.curves
    _reject("create_curve", name="LargeCurve", splines=[POLY])
    assert _state() == selected


def test_curve_fill_mode_dimensions_and_native_range_validation():
    selected = _state()
    flat = _call(
        "create_curve",
        name="FlatCurve",
        dimensions="2D",
        fill_mode="BOTH",
        splines=[{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}],
    )
    assert flat["curve"]["dimensions"] == "2D" and flat["curve"]["fill_mode"] == "BOTH"
    _reject(
        "create_curve",
        name="BadFill",
        dimensions="2D",
        fill_mode="FULL",
        splines=[{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}],
    )
    _reject(
        "create_curve",
        name="BadFill",
        fill_mode="BOTH",
        splines=[{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}],
    )
    _reject(
        "create_curve",
        name="BadTilt",
        splines=[{"type": "POLY", "points": [{"co": [0, 0, 0], "tilt": 1000}, [1, 0, 0]]}],
    )
    assert "BadFill" not in bpy.data.objects and "BadFill" not in bpy.data.curves
    assert "BadTilt" not in bpy.data.objects and "BadTilt" not in bpy.data.curves
    assert _state() == selected


def test_metaball_rotation_hide_rollback_and_active_conversion():
    selected = _state()
    created = _call(
        "create_metaball",
        name="RotatedBlob",
        elements=[{"type": "BALL", "co": [0.0, 0.0, 0.0], "rotation": [0.1, 0.2, 0.3]}],
    )
    rotation = created["metaball"]["elements"][0]["rotation"]
    assert len(rotation) == 4 and rotation[0] == pytest.approx(0.983347535, rel=1e-5)
    _reject(
        "create_metaball",
        name="BadStiffness",
        elements=[{"type": "BALL", "co": [0, 0, 0], "stiffness": 100}],
    )
    assert "BadStiffness" not in bpy.data.objects and "BadStiffness" not in bpy.data.metaballs
    assert _state() == selected

    bpy.data.objects["RotatedBlob"].data.elements[0].hide = True
    bpy.ops.object.select_all(action="DESELECT")
    bpy.data.objects["RotatedBlob"].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects["RotatedBlob"]
    converted = _call("convert_typed_data", name="RotatedBlob", target="MESH")
    assert converted["object"]["type"] == "MESH"
    assert bpy.data.objects["RotatedBlob"].type == "MESH"
    assert (
        bpy.context.view_layer.objects.active is None or bpy.context.view_layer.objects.active.name in bpy.data.objects
    )


def test_curve_spline_rollback_restores_full_state():
    from dcc_mcp_blender import _typed_data_ops as ops

    selected = _state()
    profile = _call("create_curve", name="RollbackProfile", splines=[POLY])
    _call(
        "create_curve",
        name="RollbackCurve",
        splines=[
            {
                "type": "NURBS",
                "order_u": 3,
                "endpoint_u": False,
                "resolution_u": 7,
                "radius_interpolation": "EASE",
                "points": [
                    {"co": [0, 0, 0], "weight": 1},
                    {"co": [1, 0, 0], "weight": 1},
                    {"co": [2, 0, 0], "weight": 1},
                ],
            }
        ],
    )
    _call("set_curve_properties", name="RollbackCurve", bevel_object=profile["object"]["name"])
    before = ops._curve_summary(bpy.data.objects["RollbackCurve"].data)
    original = ops._verify_spline
    ops._verify_spline = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("injected readback failure"))
    try:
        _reject("edit_curve_splines", name="RollbackCurve", splines=[POLY])
    finally:
        ops._verify_spline = original
    assert ops._curve_summary(bpy.data.objects["RollbackCurve"].data) == before
    assert _state() == selected


def test_metaball_conversion_checks_remaining_scene_state():
    _call("create_metaball", name="StateBlob", elements=[{"type": "BALL", "co": [0, 0, 0]}])
    _call("create_curve", name="StateCurve", splines=[POLY])
    bpy.context.scene.frame_set(7)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.data.objects["StateBlob"].select_set(True)
    bpy.data.objects["StateCurve"].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects["StateBlob"]

    # The host-state guard must run on metaball conversion, compare remaining
    # selection/frame/mode, and exclude only the replaced source object.
    from dcc_mcp_blender import _typed_data_ops as ops

    original = ops._check_selection_unchanged
    calls = []

    def tracking_check(bpy_module, snapshot, excluded=None):
        calls.append((snapshot, excluded))
        return original(bpy_module, snapshot, excluded)

    ops._check_selection_unchanged = tracking_check
    try:
        converted = _call("convert_typed_data", name="StateBlob", target="MESH")
    finally:
        ops._check_selection_unchanged = original
    assert calls == [((("StateCurve",), None, 7, "OBJECT"), ("StateBlob",))]
    assert converted["object"]["type"] == "MESH"
    assert bpy.data.objects["StateBlob"].type == "MESH"
    assert bpy.context.scene.frame_current == 7
    assert tuple(sorted(obj.name for obj in bpy.context.selected_objects)) == ("StateBlob", "StateCurve")
    assert bpy.data.objects["StateCurve"].select_get() is True

    # A foreign change to remaining scene state must now fail the restored guard.
    _call("create_metaball", name="GuardedBlob", elements=[{"type": "BALL", "co": [0, 0, 0]}])
    original_check = ops._check_selection_unchanged

    def corrupt_check(bpy_module, snapshot, excluded=None):
        return original_check(bpy_module, (("Foreign",), None, snapshot[2], snapshot[3]), excluded)

    ops._check_selection_unchanged = corrupt_check
    try:
        rejected = _reject("convert_typed_data", name="GuardedBlob", target="MESH")
    finally:
        ops._check_selection_unchanged = original_check
    assert rejected["success"] is False
    assert "selection, active object, frame or mode" in rejected["message"]
    assert bpy.data.objects["StateBlob"].select_get() is True
    assert bpy.data.objects["StateCurve"].select_get() is True
