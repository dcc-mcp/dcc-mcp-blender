"""Unit tests for blender-sculpt-paint with a mocked bpy module."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import yaml

from tests.conftest import load_and_call, make_mock_bpy

SKILL = "blender-sculpt-paint"


def _make_mesh(name="SculptTarget", mode="OBJECT", vertex_count=4, face_count=1):
    mesh = MagicMock()
    mesh.vertices = [SimpleNamespace(index=i, groups=[]) for i in range(vertex_count)]
    mesh.polygons = [SimpleNamespace(index=i) for i in range(face_count)]
    mesh.loops = [SimpleNamespace(index=i, vertex_index=i % vertex_count) for i in range(face_count * 4)]
    color_attr = MagicMock()
    color_attr.name = "Col"
    color_attr.data_type = "BYTE_COLOR"
    color_attr.domain = "CORNER"
    color_attr.data = [SimpleNamespace(color=[0.0, 0.0, 0.0, 1.0]) for _ in mesh.loops]
    colors = MagicMock()
    colors.active = color_attr
    colors.__len__ = MagicMock(return_value=1)
    colors.__iter__ = MagicMock(return_value=iter([color_attr]))
    colors.get = lambda key: color_attr if key == "Col" else None
    mesh.color_attributes = colors
    attribute_map = {}
    attrs = MagicMock()
    attrs.get = lambda key: attribute_map.get(key)
    attrs.new = lambda name, data_type, domain: attribute_map.setdefault(
        name,
        SimpleNamespace(
            name=name,
            data=[
                SimpleNamespace(value=0.0 if data_type == "FLOAT" else 1)
                for _ in range(vertex_count if domain == "POINT" else face_count)
            ],
        ),
    )
    mesh.attributes = attrs

    obj = MagicMock()
    obj.name = name
    obj.type = "MESH"
    obj.mode = mode
    obj.data = mesh
    obj.vertex_groups = MagicMock()
    obj.vertex_groups.__iter__ = MagicMock(return_value=iter([]))
    groups = {}
    obj.vertex_groups.get = lambda key: groups.get(key)

    def _new_group(name):
        group = SimpleNamespace(name=name, index=len(groups))
        group.add = lambda indices, weight, mode: [
            mesh.vertices[i].groups.append(SimpleNamespace(group=group.index, weight=float(weight)))
            for i in indices
            if 0 <= i < len(mesh.vertices)
        ]
        groups[name] = group
        return group

    obj.vertex_groups.new = _new_group
    obj.select_set = MagicMock()
    obj.data.vertex_count = vertex_count
    return obj, attribute_map


def _make_bpy(obj, *, background=True, blender_version=(5, 1, 1)):
    bpy = make_mock_bpy(app_attrs={"version": blender_version, "background": background})
    bpy.data.objects.get = lambda name: obj if name == obj.name else None
    bpy.context.selected_objects = []
    bpy.context.active_object = obj
    bpy.context.view_layer.objects.active = obj

    sculpt = SimpleNamespace(
        brush=SimpleNamespace(name="Draw", sculpt_tool="DRAW", size=10, strength=0.5, color=[1, 0, 0, 1], blend="MIX"),
        use_symmetry_x=False,
        use_symmetry_y=False,
        use_symmetry_z=False,
        use_symmetry_feather=0.0,
        use_cavity=False,
        detail_size=0.5,
        detail_percent=20.0,
        constant_detail_resolution=0.0,
        use_automasking_topology=False,
        use_automasking_face_sets=False,
        use_automasking_cavity=False,
    )
    paint_brush = SimpleNamespace(name="Paint Hard", size=20, strength=0.5, color=[0, 0, 0, 1], blend="MIX")
    vertex_paint = SimpleNamespace(brush=paint_brush)
    weight_paint = SimpleNamespace(brush=paint_brush)
    image_paint = SimpleNamespace(brush=paint_brush)
    bpy.context.scene.tool_settings = SimpleNamespace(
        sculpt=sculpt, vertex_paint=vertex_paint, weight_paint=weight_paint, image_paint=image_paint
    )
    bpy.data.brushes = MagicMock()
    bpy.data.brushes.get = lambda name: sculpt.brush if name == "Draw" else None
    bpy.ops.object.mode_set = MagicMock(side_effect=lambda mode: setattr(obj, "mode", mode))
    bpy.ops.sculpt.mask_init = MagicMock(return_value={"FINISHED"})
    bpy.ops.sculpt.face_sets_init = MagicMock(return_value={"FINISHED"})
    bpy.ops.sculpt.face_sets_create = MagicMock(return_value={"FINISHED"})
    bpy.ops.paint.hide_show = MagicMock(return_value={"FINISHED"})
    bpy.ops.paint.hide_show.poll = MagicMock(return_value=True)
    bpy.ops.paint.hide_show_all = MagicMock(return_value={"FINISHED"})
    bpy.ops.paint.hide_show_all.poll = MagicMock(return_value=True)
    bpy.ops.paint.visibility_invert = MagicMock(return_value={"FINISHED"})
    bpy.ops.paint.visibility_invert.poll = MagicMock(return_value=True)
    from contextlib import nullcontext

    area = SimpleNamespace(type="VIEW_3D", regions=[SimpleNamespace(type="WINDOW")])
    bpy.context.screen = SimpleNamespace(areas=[area])
    bpy.context.temp_override = lambda **kwargs: nullcontext()
    bpy.ops.paint.mask_flood_fill = MagicMock(return_value={"FINISHED"})
    bpy.ops.object.voxel_remesh = MagicMock(return_value={"FINISHED"})
    bpy.ops.object.multires_subdivide = MagicMock(return_value={"FINISHED"})
    bpy.ops.object.modifier_apply = MagicMock(return_value={"FINISHED"})
    return bpy


def _call(script, bpy, **kwargs):
    return load_and_call("{}/scripts/{}.py".format(SKILL, script), bpy, **kwargs)


def test_capabilities_report_version_dependent_properties():
    obj, _ = _make_mesh()
    bpy = _make_bpy(obj)
    bpy.context.scene.tool_settings.image_paint = SimpleNamespace(brush=None)

    result = _call("get_sculpt_paint_capabilities", bpy)
    assert result["success"] is True
    caps = result["context"]["capabilities"]
    assert caps["blender_version"] == [5, 1, 1]
    assert caps["properties"]["use_symmetry_x"]["available"] is True
    assert caps["properties"]["use_symmetry_x"]["property"] == "use_symmetry_x"
    assert caps["properties"]["use_dyntopo"]["available"] is False
    assert caps["image_paint_mask_sync"] is False
    assert caps["operators"]["voxel_remesh"] is True


def test_precondition_failures_for_missing_non_mesh_and_wrong_mode():
    obj, _ = _make_mesh(mode="OBJECT")
    bpy = _make_bpy(obj)
    bpy.data.objects.get = lambda name: None

    missing = _call("enter_sculpt_mode", bpy, object_name="Missing")
    assert missing["success"] is False
    assert missing["context"]["object_name"] == "Missing"

    obj.type = "LIGHT"
    bpy.data.objects.get = lambda name: obj
    non_mesh = _call("enter_sculpt_mode", bpy, object_name=obj.name)
    assert non_mesh["success"] is False
    assert non_mesh["message"] == "Object is not a mesh"

    obj.type = "MESH"
    wrong = _call("get_sculpt_settings", bpy, object_name=obj.name)
    assert wrong["success"] is False
    assert wrong["context"]["required_mode"] == "SCULPT"
    assert wrong["context"]["active_mode"] == "OBJECT"


def test_enter_and_exit_sculpt_mode_readback():
    obj, _ = _make_mesh(mode="OBJECT")
    bpy = _make_bpy(obj)

    entered = _call("enter_sculpt_mode", bpy, object_name=obj.name, brush="Draw")
    assert entered["success"] is True
    assert entered["context"]["active_mode"] == "SCULPT"
    assert entered["context"]["object_name"] == obj.name
    assert entered["context"]["brush"]["name"] == "Draw"
    assert bpy.context.scene.tool_settings.sculpt.brush.name == "Draw"

    exited = _call("exit_sculpt_mode", bpy, object_name=obj.name)
    assert exited["success"] is True
    assert exited["context"]["active_mode"] == "OBJECT"

    bad_brush = _call("enter_sculpt_mode", bpy, object_name=obj.name, brush="Unknown")
    assert bad_brush["success"] is False


def test_readonly_brush_uses_asset_weak_reference():
    obj, _ = _make_mesh(mode="SCULPT")
    bpy = _make_bpy(obj)
    sculpt = bpy.context.scene.tool_settings.sculpt
    sculpt.bl_rna = SimpleNamespace(properties={"brush": SimpleNamespace(is_readonly=True)})
    sculpt.brush_asset_reference = SimpleNamespace(
        asset_library_type="ESSENTIALS",
        asset_library_identifier="",
        relative_asset_identifier="brushes/essentials_brushes.blend/Brush/Draw",
    )
    bpy.ops.brush = MagicMock()
    bpy.ops.brush.asset_activate = MagicMock(
        side_effect=lambda **_kwargs: setattr(sculpt, "brush", SimpleNamespace(name="Clay")) or {"FINISHED"}
    )
    bpy.data.brushes.get = lambda name: sculpt.brush if name == "Draw" else None
    bpy.data.brushes.__iter__ = MagicMock(return_value=iter([sculpt.brush]))

    result = _call("set_sculpt_settings", bpy, object_name=obj.name, brush="Clay")
    assert result["success"] is True
    assert result["context"]["brush_selection"]["method"] == "asset_activate"
    assert bpy.ops.brush.asset_activate.call_args.kwargs["relative_asset_identifier"] == (
        "brushes/essentials_brushes.blend/Brush/Clay"
    )

    listed = _call("list_sculpt_brushes", bpy)
    assert listed["success"] is True
    assert listed["context"]["brushes"][0]["name"] == "Draw"
    assert "asset_library_type" not in listed["context"]["brushes"][0]


def test_sculpt_settings_and_capability_guards():
    obj, _ = _make_mesh(mode="SCULPT")
    bpy = _make_bpy(obj)

    read = _call("get_sculpt_settings", bpy, object_name=obj.name)
    assert read["success"] is True
    assert read["context"]["settings"]["use_symmetry_x"]["value"] is False

    updated = _call(
        "set_sculpt_settings",
        bpy,
        object_name=obj.name,
        symmetry_x=True,
        use_cavity=True,
        detail_size=0.75,
        settings={"use_automasking_topology": True},
    )
    assert updated["success"] is True
    assert updated["context"]["settings"]["use_symmetry_x"]["value"] is True
    assert bpy.context.scene.tool_settings.sculpt.use_symmetry_x is True
    assert bpy.context.scene.tool_settings.sculpt.detail_size == 0.75

    unsupported = _call("set_sculpt_settings", bpy, object_name=obj.name, settings={"use_dyntopo": True})
    assert unsupported["success"] is False
    assert unsupported["context"]["errors"][0]["property"] == "use_dyntopo"

    detail = _call("set_sculpt_detail", bpy, object_name=obj.name, detail_size=0.8)
    assert detail["success"] is True
    assert detail["context"]["settings"]["detail_size"]["value"] == 0.8

    legacy = _call("set_sculpt_detail", bpy, object_name=obj.name, use_dyntopo=True)
    assert legacy["success"] is False
    assert legacy["context"]["unsupported"] == ["use_dyntopo"]


def test_sculpt_clamp_errors_preserve_actual_and_distinguish_float_rounding():
    obj, _ = _make_mesh(mode="SCULPT")
    bpy = _make_bpy(obj)

    class ClampingSculpt:
        def __init__(self):
            self.detail_size = 0.5
            self.detail_percent = 20.0
            self.constant_detail_resolution = 1.0
            self.bl_rna = SimpleNamespace(
                properties={
                    "detail_size": SimpleNamespace(is_readonly=False, hard_min=0.5, hard_max=40.0),
                    "detail_percent": SimpleNamespace(is_readonly=False, hard_min=0.5, hard_max=100.0),
                    "constant_detail_resolution": SimpleNamespace(is_readonly=False, hard_min=1e-4, hard_max=1e6),
                }
            )

        def __setattr__(self, name, value):
            if name == "detail_size":
                value = max(0.5, min(40.0, float(value)))
            elif name == "detail_percent":
                # Simulate 32-bit C float rounding in Blender RNA (35.1 -> 35.099998474121094).
                import struct

                value = struct.unpack("f", struct.pack("f", max(0.5, min(100.0, float(value)))))[0]
            elif name == "constant_detail_resolution":
                value = max(1e-4, min(1e6, float(value)))
            object.__setattr__(self, name, value)

    bpy.context.scene.tool_settings.sculpt = ClampingSculpt()

    rounded = _call("set_sculpt_detail", bpy, object_name=obj.name, detail_percent=35.1)
    assert rounded["success"] is True

    tiny_clamped = _call("set_sculpt_detail", bpy, object_name=obj.name, constant_detail_resolution=0.000095)
    assert tiny_clamped["success"] is False
    assert tiny_clamped["message"] == "Sculpt value out of range"
    assert tiny_clamped["context"]["unsupported"] == []
    assert tiny_clamped["context"]["clamped"]["constant_detail_resolution"]["actual"] == pytest.approx(1e-4)

    clamped_detail = _call("set_sculpt_detail", bpy, object_name=obj.name, detail_size=0.05)
    assert clamped_detail["success"] is False
    assert clamped_detail["message"] == "Sculpt value out of range"
    assert "0.5" in clamped_detail["error"]
    assert "0.05" in clamped_detail["error"]
    assert clamped_detail["context"]["unsupported"] == []
    assert clamped_detail["context"]["clamped"]["detail_size"]["actual"] == pytest.approx(0.5)

    clamped_setting = _call("set_sculpt_settings", bpy, object_name=obj.name, detail_size=0.05)
    assert clamped_setting["success"] is False
    assert clamped_setting["message"] == "Sculpt value out of range"
    assert "0.5" in clamped_setting["error"]
    assert "0.05" in clamped_setting["error"]
    assert clamped_setting["context"]["clamped"]["detail_size"]["actual"] == pytest.approx(0.5)

    mixed = _call("set_sculpt_detail", bpy, object_name=obj.name, detail_size=0.05, use_dyntopo=True)
    assert mixed["success"] is False
    assert mixed["message"] == "Sculpt settings update failed"
    assert mixed["context"]["unsupported"] == ["use_dyntopo"]
    assert mixed["context"]["clamped"]["detail_size"]["actual"] == pytest.approx(0.5)


def test_sculpt_mask_face_sets_and_visibility():
    obj, attrs = _make_mesh(mode="SCULPT", vertex_count=4, face_count=2)
    bpy = _make_bpy(obj)

    masked = _call("set_sculpt_mask", bpy, object_name=obj.name, action="set", vertex_indices=[0, 2], value=0.75)
    assert masked["success"] is True
    assert masked["context"]["masked_vertex_count"] == 2
    assert attrs[".sculpt_mask"].data[0].value == pytest.approx(0.75)

    added = _call("set_sculpt_mask", bpy, object_name=obj.name, action="add", vertex_indices=[0], value=0.25)
    assert added["success"] is True
    assert attrs[".sculpt_mask"].data[0].value == pytest.approx(1.0)

    inverted = _call("set_sculpt_mask", bpy, object_name=obj.name, action="invert")
    assert inverted["success"] is True
    assert attrs[".sculpt_mask"].data[0].value == pytest.approx(0.0)

    oob = _call("set_sculpt_mask", bpy, object_name=obj.name, action="set", vertex_indices=[99])
    assert oob["success"] is False

    cleared = _call("set_sculpt_mask", bpy, object_name=obj.name, action="clear")
    assert cleared["success"] is True
    assert cleared["context"]["masked_vertex_count"] == 0

    faces = _call("set_sculpt_face_sets", bpy, object_name=obj.name, action="set", face_indices=[1], face_set=3)
    assert faces["success"] is True
    assert faces["context"]["distinct_face_sets"] == [1, 3]
    assert attrs[".sculpt_face_set"].data[1].value == 3

    bad_face = _call("set_sculpt_face_sets", bpy, object_name=obj.name, action="set", face_indices=[1], face_set=0)
    assert bad_face["success"] is False

    # Background sessions cannot execute viewport gestures safely.
    visibility = _call("set_sculpt_visibility", bpy, object_name=obj.name, action="show_all")
    assert visibility["success"] is False
    assert visibility["message"] == "Interactive viewport required"
    assert not bpy.ops.paint.hide_show_all.called

    bpy.app.background = False
    visibility = _call("set_sculpt_visibility", bpy, object_name=obj.name, action="show_all")
    assert visibility["success"] is True
    assert bpy.ops.paint.hide_show_all.called


def test_sculpt_stroke_separated_from_setup():
    obj, _ = _make_mesh(mode="SCULPT")
    bpy = _make_bpy(obj, background=True)
    result = _call("apply_sculpt_stroke", bpy, object_name=obj.name, stroke_type="draw", radius=0.2, strength=0.4)
    assert result["success"] is False
    assert result["message"] == "Interactive sculpt session required"
    assert result["context"]["job"]["status"] == "not_executed"

    bpy.app.background = False
    planned = _call("apply_sculpt_stroke", bpy, object_name=obj.name, stroke_type="smooth")
    assert planned["success"] is True
    assert planned["context"]["job"]["status"] == "planned"

    invalid = _call("apply_sculpt_stroke", bpy, object_name=obj.name, strength=1.5)
    assert invalid["success"] is False


def test_multires_lifecycle():
    obj, _ = _make_mesh(mode="OBJECT")
    bpy = _make_bpy(obj)
    modifiers = {}
    obj.modifiers.get = lambda name: modifiers.get(name)
    obj.modifiers.new = lambda name, type: modifiers.setdefault(
        name,
        SimpleNamespace(
            name=name,
            type=type,
            levels=0,
            sculpt_levels=0,
            render_levels=0,
            total_levels=0,
            use_creases=False,
            use_custom_normals=False,
        ),
    )
    obj.modifiers.remove = lambda mod: modifiers.pop(getattr(mod, "name", mod), None)

    missing = _call("get_multires", bpy, object_name=obj.name)
    assert missing["success"] is False

    # add_multires must reject sculpt_levels > levels before creating a modifier.
    impossible_zero = _call("add_multires", bpy, object_name=obj.name, levels=0, sculpt_levels=2)
    assert impossible_zero["success"] is False
    assert impossible_zero["message"] == "Multires level out of range"
    assert obj.modifiers.get("Multires") is None

    impossible_one = _call("add_multires", bpy, object_name=obj.name, levels=1, sculpt_levels=2)
    assert impossible_one["success"] is False
    assert impossible_one["message"] == "Multires level out of range"
    assert obj.modifiers.get("Multires") is None

    added = _call("add_multires", bpy, object_name=obj.name, levels=0)
    assert added["success"] is True
    assert added["context"]["multires"]["levels"] == 0
    bpy.ops.object.multires_subdivide = MagicMock(
        side_effect=lambda modifier: (
            setattr(modifiers[modifier], "levels", modifiers[modifier].levels + 1),
            {"FINISHED"},
        )[1]
    )
    added_level = _call("add_multires", bpy, object_name=obj.name, levels=1)
    assert added_level["success"] is False  # modifier already exists

    duplicate = _call("add_multires", bpy, object_name=obj.name)
    assert duplicate["success"] is False

    # Levels above total_levels must be rejected rather than silently clamped.
    too_high = _call("configure_multires", bpy, object_name=obj.name, levels=2)
    assert too_high["success"] is False
    assert too_high["message"] == "Multires level out of range"

    configured = _call("configure_multires", bpy, object_name=obj.name, levels=0, render_levels=0, use_creases=True)
    assert configured["success"] is True
    assert configured["context"]["multires"]["render_levels"] == 0
    assert configured["context"]["multires"]["use_creases"] is True

    read = _call("get_multires", bpy, object_name=obj.name)
    assert read["success"] is True
    assert read["context"]["multires"]["levels"] == 0

    bpy.ops.object.multires_subdivide = MagicMock(
        side_effect=lambda modifier: (
            setattr(modifiers[modifier], "total_levels", modifiers[modifier].total_levels + 1),
            {"FINISHED"},
        )[1]
    )
    subdivided = _call("subdivide_multires", bpy, object_name=obj.name)
    assert subdivided["success"] is True
    assert bpy.ops.object.multires_subdivide.called

    removed = _call("remove_multires", bpy, object_name=obj.name)
    assert removed["success"] is True
    assert removed["context"]["verified"] is True if "verified" in removed["context"] else removed["success"] is True
    assert obj.modifiers.get("Multires") is None


def test_remesh_variants_and_guards():
    obj, _ = _make_mesh(mode="OBJECT")
    bpy = _make_bpy(obj)
    modifiers = {}
    obj.modifiers.get = lambda name: modifiers.get(name)
    obj.modifiers.new = lambda name, type: modifiers.setdefault(
        name, SimpleNamespace(name=name, type=type, mode="", voxel_size=0.0, adaptivity=0.0, octree_depth=1)
    )
    obj.modifiers.remove = lambda mod: modifiers.pop(getattr(mod, "name", mod), None)
    bpy.context.scene.remesh_voxel = SimpleNamespace(voxel_size=0.1, adaptivity=0.0)

    voxel = _call("voxel_remesh", bpy, object_name=obj.name, voxel_size=0.02, adaptivity=0.1)
    assert voxel["success"] is True
    assert voxel["context"]["method"] == "voxel_remesh_operator"
    assert bpy.ops.object.voxel_remesh.called
    assert bpy.context.scene.remesh_voxel.voxel_size == 0.1  # restored
    assert voxel["context"]["active_mode"] == "OBJECT"

    del bpy.context.scene.remesh_voxel
    modifier_voxel = _call("voxel_remesh", bpy, object_name=obj.name, voxel_size=0.02)
    assert modifier_voxel["success"] is True
    assert modifier_voxel["context"]["method"] == "remesh_modifier"
    assert modifiers["VoxelRemesh"].mode == "VOXEL"

    remeshed = _call("mesh_remesh", bpy, object_name=obj.name, mode="SMOOTH", voxel_size=0.03)
    assert remeshed["success"] is True
    assert bpy.ops.object.modifier_apply.called

    bad = _call("voxel_remesh", bpy, object_name=obj.name, voxel_size=-1)
    assert bad["success"] is False
    obj.mode = "EDIT"
    assert _call("mesh_remesh", bpy, object_name=obj.name)["success"] is False


def test_temp_modifier_cleanup_with_invalidated_rna():
    """Applying a modifier must not touch its StructRNA after invalidation."""

    obj, _ = _make_mesh(mode="OBJECT")
    bpy = _make_bpy(obj)
    bpy.context.scene.remesh_voxel = None  # force the REMESH modifier path
    modifiers = {}
    obj.modifiers.get = lambda name: modifiers.get(name)
    obj.modifiers.__class__.__contains__ = lambda _self, name: name in modifiers

    class InvalidatingModifier:
        def __init__(self, name, type):
            self._name = name
            self.type = type
            self.mode = ""
            self.voxel_size = 0.0
            self.adaptivity = 0.0
            self.invalidated = False

        @property
        def name(self):
            if self.invalidated:
                raise ReferenceError("StructRNA of this Modifier has been removed")
            return self._name

    def _new_modifier(name, type):
        mod = InvalidatingModifier(name, type)
        modifiers[name] = mod
        return mod

    obj.modifiers.new = _new_modifier
    obj.modifiers.__getitem__ = lambda _self, name: modifiers[name]
    obj.modifiers.remove = lambda mod: modifiers.pop(getattr(mod, "_name", None) or mod, None)

    def _apply(modifier):
        modifiers[modifier].invalidated = True
        modifiers.pop(modifier, None)
        return {"FINISHED"}

    bpy.ops.object.modifier_apply = MagicMock(side_effect=_apply)
    voxel = _call("voxel_remesh", bpy, object_name=obj.name, voxel_size=0.02)
    assert voxel["success"] is True, voxel
    assert voxel["context"]["method"] == "remesh_modifier"
    assert not modifiers

    def _raise(modifier):
        modifiers[modifier].invalidated = True
        raise RuntimeError("multi-user mesh")

    bpy.ops.object.modifier_apply = MagicMock(side_effect=_raise)
    failed = _call("voxel_remesh", bpy, object_name=obj.name, voxel_size=0.02)
    assert failed["success"] is False
    assert failed["context"]["modifier_name"] == "VoxelRemesh"
    assert not modifiers


def test_paint_setup_and_preconditions():
    obj, _ = _make_mesh(mode="OBJECT")
    bpy = _make_bpy(obj)

    entered = _call(
        "enter_paint_mode", bpy, object_name=obj.name, paint_mode="VERTEX_PAINT", create_color_attribute=True
    )
    assert entered["success"] is True
    assert entered["context"]["active_mode"] == "VERTEX_PAINT"
    assert entered["context"]["brush"]["name"] == "Paint Hard"

    brush = _call("set_paint_brush", bpy, object_name=obj.name, color=[1, 0, 0, 1], size=32, strength=0.8, blend="MIX")
    assert brush["success"] is True
    assert brush["context"]["brush"]["size"] == 32

    bad_color = _call("set_paint_brush", bpy, object_name=obj.name, color=[2, 0, 0, 1])
    assert bad_color["success"] is False

    state = _call("get_paint_state", bpy, object_name=obj.name)
    assert state["success"] is True
    assert state["context"]["paint_data"]["active_color_attribute"] == "Col"

    assert _call("enter_paint_mode", bpy, object_name=obj.name, paint_mode="TEXTURE_PAINT")["success"] is True
    mask = _call("set_paint_mask", bpy, object_name=obj.name, mask_sync="MASK")
    assert mask["success"] is False  # Blender 5.1 removed image_paint.masking
    assert mask["message"] == "Paint mask synchronization unavailable"


def test_bounded_paint_data_edits():
    obj, _ = _make_mesh(mode="VERTEX_PAINT")
    bpy = _make_bpy(obj)

    color = _call("set_vertex_color", bpy, object_name=obj.name, vertex_indices=[0, 1], color=[1, 0, 0, 1])
    assert color["success"] is True
    assert color["context"]["slots_written"] >= 2
    assert color["context"]["readback"][0]["color"] == pytest.approx([1, 0, 0, 1])
    assert color["context"]["unique_vertex_count"] == 2
    assert color["postcondition"]["expected"] == 2
    assert color["postcondition"]["actual"] == 2

    # Duplicated indices are processed once; counts follow unique vertices.
    dedup = _call("set_vertex_color", bpy, object_name=obj.name, vertex_indices=[0, 0], color=[0, 1, 0, 1])
    assert dedup["success"] is True
    assert dedup["context"]["unique_vertex_count"] == 1
    assert dedup["postcondition"]["expected"] == 1
    assert dedup["postcondition"]["actual"] == 1
    assert dedup["context"]["readback_count"] == 1
    assert "Updated 1 vertex color value(s)" in dedup["message"]

    # Partial blend must compare stored colors against current*(1-f) + target*f.
    blended = _call("set_vertex_color", bpy, object_name=obj.name, vertex_indices=[0], color=[1, 0, 1, 1], blend=0.5)
    assert blended["success"] is True
    assert blended["context"]["readback"][0]["color"] == pytest.approx([0.5, 0.5, 0.5, 1.0])
    assert blended["context"]["slots_matched"] == blended["context"]["slots_written"]

    # Stored color mismatch (even on a later slot) must fail verification.
    class MismatchSlot:
        def __init__(self, color):
            self._color = list(color)

        @property
        def color(self):
            return list(self._color)

        @color.setter
        def color(self, value):
            self._color = [0.0, 0.0, 0.0, 1.0]  # simulate ignored/wrong write

    obj.data.color_attributes.active.data[0] = MismatchSlot([0.0, 0.0, 0.0, 1.0])
    mismatch = _call("set_vertex_color", bpy, object_name=obj.name, vertex_indices=[0], color=[1, 0, 0, 1])
    assert mismatch["success"] is False
    assert mismatch["message"] == "Vertex color readback mismatch"
    assert mismatch["context"]["verified"] is False
    assert mismatch["context"]["mismatch_count"] >= 1
    assert mismatch["context"]["mismatches"][0]["expected"] == pytest.approx([1.0, 0.0, 0.0, 1.0])
    assert mismatch["context"]["mismatches"][0]["actual"] == pytest.approx([0.0, 0.0, 0.0, 1.0])

    wrong = _call("set_vertex_weight", bpy, object_name=obj.name, vertex_indices=[0], group_name="Arm", weight=0.5)
    assert wrong["success"] is False
    assert wrong["context"]["required_mode"] == "WEIGHT_PAINT"

    obj.mode = "WEIGHT_PAINT"
    weight = _call(
        "set_vertex_weight",
        bpy,
        object_name=obj.name,
        vertex_indices=[0],
        group_name="Arm",
        weight=0.75,
        create_group=True,
    )
    assert weight["success"] is True
    stored = [item for item in obj.data.vertices[0].groups if item.group == 0]
    assert len(stored) == 1
    assert stored[0].weight == pytest.approx(0.75)
    assert weight["context"]["readback"][0]["weight"] == pytest.approx(0.75)

    obj.mode = "TEXTURE_PAINT"
    image = MagicMock()
    image.size = (2, 2)
    pixels = [0.0] * 16
    image.pixels.__getitem__ = lambda _self, index: pixels[index]
    image.pixels.__setitem__ = lambda _self, index, value: pixels.__setitem__(index, value)
    image.pixels.__iter__ = lambda _self: iter(pixels)
    image.pixels.__len__ = lambda _self: len(pixels)
    image.pixels.foreach_set = lambda values: pixels.__setitem__(slice(None), values)
    bpy.data.images.get = lambda name: image if name == "PaintTex" else None
    pixel = _call(
        "set_texture_paint_color",
        bpy,
        object_name=obj.name,
        image_name="PaintTex",
        uv_coordinates=[0.25, 0.25],
        color=[0, 1, 0, 1],
    )
    assert pixel["success"] is True
    assert pixel["context"]["color"] == pytest.approx([0, 1, 0, 1])
    assert (
        _call(
            "set_texture_paint_color",
            bpy,
            object_name=obj.name,
            image_name="Missing",
            uv_coordinates=[0.5, 0.5],
            color=[1, 1, 1, 1],
        )["success"]
        is False
    )


def test_tools_yaml_contract_and_matches_operations_module():
    import ast
    from pathlib import Path

    root = Path("src/dcc_mcp_blender")
    doc = yaml.safe_load((root / "skills" / SKILL / "tools.yaml").read_text(encoding="utf-8"))
    tools = {tool["name"]: tool for tool in doc["tools"]}
    tree = ast.parse((root / "_sculpt_paint_ops.py").read_text(encoding="utf-8"))
    operations = {
        node.name for node in tree.body if isinstance(node, ast.FunctionDef) and not node.name.startswith("_")
    }
    assert set(tools) == operations
    for name, tool in tools.items():
        assert tool["execution"] == "sync"
        assert tool["affinity"] == "main"
        assert tool["annotations"]["open_world_hint"] is False
        assert (root / "skills" / SKILL / tool["source_file"]).is_file()
