"""Real Blender smoke tests for the typed sculpt and paint skill."""

from __future__ import annotations

import pytest

bpy = pytest.importorskip("bpy", reason="requires a native Blender interpreter")
pytestmark = pytest.mark.e2e

from tests.e2e.conftest import load_skill  # noqa: E402


def _skill(name):
    return load_skill("blender-sculpt-paint", name).main


@pytest.fixture
def mesh():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    data = bpy.data.meshes.new("SculptPaintMesh")
    data.from_pydata(
        [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)],
        [],
        [(0, 1, 2, 3)],
    )
    obj = bpy.data.objects.new("SculptPaintTarget", data)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    return obj


def test_native_sculpt_capabilities_setup_masks_and_multires(mesh):
    caps = _skill("get_sculpt_paint_capabilities")()
    assert caps["success"] is True
    assert caps["context"]["capabilities"]["properties"]["use_symmetry_x"]["available"] is True
    assert caps["context"]["capabilities"]["operators"]["voxel_remesh"] is True

    # Context-sensitive setup requires SCULPT mode.
    assert _skill("get_sculpt_settings")(object_name=mesh.name)["success"] is False

    entered = _skill("enter_sculpt_mode")(object_name=mesh.name)
    assert entered["success"] is True
    assert entered["context"]["active_mode"] == "SCULPT"
    assert entered["context"]["object_name"] == mesh.name

    configured = _skill("set_sculpt_settings")(object_name=mesh.name, symmetry_x=True, detail_size=0.75)
    assert configured["success"] is True
    assert configured["context"]["settings"]["use_symmetry_x"]["value"] is True
    assert configured["context"]["settings"]["detail_size"]["value"] == pytest.approx(0.75)

    clamped = _skill("set_sculpt_detail")(object_name=mesh.name, detail_size=0.05)
    assert clamped["success"] is False
    assert clamped["message"] == "Sculpt value out of range"
    assert clamped["context"]["unsupported"] == []
    assert clamped["context"]["clamped"]["detail_size"]["actual"] == pytest.approx(0.5)
    assert clamped["context"]["errors"][0]["error"]["context"]["actual"] == pytest.approx(0.5)

    detail = _skill("set_sculpt_detail")(object_name=mesh.name, detail_percent=35.1)
    assert detail["success"] is True
    assert detail["context"]["settings"]["detail_percent"]["value"] == pytest.approx(35.1, abs=1e-4)

    # Legacy dyntopo toggle reports an explicit capability failure on Blender 5.x.
    legacy = _skill("set_sculpt_detail")(object_name=mesh.name, use_dyntopo=True)
    assert legacy["success"] is False
    assert "use_dyntopo" in legacy["context"]["unsupported"]

    masked = _skill("set_sculpt_mask")(object_name=mesh.name, action="set", vertex_indices=[0, 1], value=1.0)
    assert masked["success"] is True
    assert masked["context"]["masked_vertex_count"] == 2
    assert mesh.data.attributes[".sculpt_mask"].data[0].value == pytest.approx(1.0)

    faces = _skill("set_sculpt_face_sets")(object_name=mesh.name, action="set", face_indices=[0], face_set=4)
    assert faces["success"] is True
    assert faces["context"]["distinct_face_sets"] == [4]

    stroke = _skill("apply_sculpt_stroke")(object_name=mesh.name)
    assert stroke["success"] is False  # background mode has no 3D view gesture context

    exited = _skill("exit_sculpt_mode")(object_name=mesh.name)
    assert exited["success"] is True
    assert exited["context"]["active_mode"] == "OBJECT"

    added = _skill("add_multires")(object_name=mesh.name, levels=1)
    assert added["success"] is True
    assert added["context"]["multires"]["levels"] == 1
    assert _skill("get_multires")(object_name=mesh.name)["success"] is True

    subdivided = _skill("subdivide_multires")(object_name=mesh.name)
    assert subdivided["success"] is True
    assert subdivided["context"]["multires"]["total_levels"] >= 1

    configured_multi = _skill("configure_multires")(object_name=mesh.name, levels=1, render_levels=2)
    assert configured_multi["success"] is True
    assert configured_multi["context"]["multires"]["render_levels"] == 2

    removed = _skill("remove_multires")(object_name=mesh.name)
    assert removed["success"] is True
    assert mesh.modifiers.get("Multires") is None


def test_native_remesh_and_paint_data(mesh):
    voxel = _skill("voxel_remesh")(object_name=mesh.name, voxel_size=0.5)
    assert voxel["success"] is True, voxel
    assert voxel["context"]["active_mode"] == "OBJECT"

    remeshed = _skill("mesh_remesh")(object_name=mesh.name, mode="VOXEL", voxel_size=0.5)
    assert remeshed["success"] is True
    assert remeshed["context"]["polygon_count"] > 0

    # Paint data tools require the matching mode.
    assert _skill("set_vertex_color")(object_name=mesh.name, vertex_indices=[0], color=[1, 0, 0, 1])["success"] is False

    entered = _skill("enter_paint_mode")(object_name=mesh.name, paint_mode="VERTEX_PAINT", create_color_attribute=True)
    assert entered["success"] is True
    assert entered["context"]["active_mode"] == "VERTEX_PAINT"

    brush = _skill("set_paint_brush")(object_name=mesh.name, color=[0.2, 0.4, 0.6], size=16, strength=0.8)
    assert brush["success"] is True
    assert brush["context"]["brush"]["size"] == 16

    color = _skill("set_vertex_color")(object_name=mesh.name, vertex_indices=[0], color=[1, 0, 0, 1])
    assert color["success"] is True
    assert color["context"]["slots_written"] >= 1
    assert color["context"]["slots_matched"] == color["context"]["slots_written"]
    assert color["context"]["readback"][0]["color"] == pytest.approx([1.0, 0.0, 0.0, 1.0])

    blended = _skill("set_vertex_color")(object_name=mesh.name, vertex_indices=[0], color=[0, 0, 1, 1], blend=0.5)
    assert blended["success"] is True, blended
    assert blended["context"]["slots_matched"] == blended["context"]["slots_written"]
    assert blended["context"]["readback"][0]["color"] == pytest.approx([0.5, 0.0, 0.5, 1.0], abs=0.005)

    state = _skill("get_paint_state")(object_name=mesh.name)
    assert state["success"] is True
    assert len(state["context"]["paint_data"]["color_attributes"]) >= 1
    assert state["context"]["active_mode"] == "VERTEX_PAINT"
    assert state["context"]["object_name"] == mesh.name

    assert _skill("enter_paint_mode")(object_name=mesh.name, paint_mode="WEIGHT_PAINT")["success"] is True
    weight = _skill("set_vertex_weight")(
        object_name=mesh.name, vertex_indices=[0], group_name="Deform", weight=0.75, create_group=True
    )
    assert weight["success"] is True
    assert weight["context"]["readback"][0]["weight"] == pytest.approx(0.75)

    assert _skill("enter_paint_mode")(object_name=mesh.name, paint_mode="TEXTURE_PAINT")["success"] is True
    image = bpy.data.images.new("PaintCanvas", width=4, height=4, alpha=True)
    pixel = _skill("set_texture_paint_color")(
        object_name=mesh.name,
        image_name=image.name,
        uv_coordinates=[0.25, 0.25],
        color=[0.0, 1.0, 0.0, 1.0],
    )
    assert pixel["success"] is True
    assert pixel["context"]["color"] == pytest.approx([0.0, 1.0, 0.0, 1.0])
    x, y = pixel["context"]["pixel"]
    assert image.pixels[(y * image.size[0] + x) * 4 + 1] == pytest.approx(1.0)

    # Paint mask synchronization is capability-gated; check it in TEXTURE_PAINT.
    supports_mask_sync = _skill("get_sculpt_paint_capabilities")()["context"]["capabilities"]["image_paint_mask_sync"]
    mask = _skill("set_paint_mask")(object_name=mesh.name, mask_sync="MASK")
    if supports_mask_sync:
        assert mask["success"] is True, mask
        assert mask["context"]["paint_mask"]["mask_sync"] == "MASK"
    else:
        assert mask["success"] is False, mask
        assert mask["message"] == "Paint mask synchronization unavailable"
