"""Offline unit tests for read-only Grease Pencil ops using Blender doubles.

Covers legacy GPencil (Blender 3.6-style), Grease Pencil v3 (Blender 4.x/5.x),
Blender 4.3 transition ``grease_pencils_v3`` detection, annotation-only
``bpy.ops.gpencil`` in Blender 5.x, hosts without Grease Pencil, missing
object/layer/frame errors, and bounded stroke/point truncation.
"""

from __future__ import annotations

import sys
import types
from typing import Any, Dict, List, Optional

from dcc_mcp_blender import _grease_pencil_ops as gp_ops


class _FakeEnumItem:
    def __init__(self, identifier: str):
        self.identifier = identifier


class _FakePropertyMeta:
    def __init__(self, enum_items: List[str]):
        self.enum_items = [_FakeEnumItem(item) for item in enum_items]


class _FakeRnaType:
    def __init__(self, identifier: str, properties: Optional[Dict[str, Any]] = None):
        self.identifier = identifier
        self.properties = properties or {}


class _FakeMaterial:
    def __init__(self, name: str):
        self.name = name


class _FakeMaterialSlot:
    def __init__(self, name: str):
        self.name = name
        self.material = _FakeMaterial(name)


class _FakeMaskLayer:
    def __init__(self, name: str, hide: bool = False, invert: bool = False):
        self.name = name
        self.hide = hide
        self.invert = invert


class _FakeAttribute:
    def __init__(self, name: str, data_type: str, domain: str, length: int):
        self.name = name
        self.data_type = data_type
        self.domain = domain
        self.data = [0] * length


class _FakeNamedCollection(list):
    def __init__(self, items: Optional[List[Any]] = None, *, active: Any = None, rna_id: Optional[str] = None):
        super().__init__(items or [])
        self.active = active
        if rna_id is not None:
            self.bl_rna = _FakeRnaType(rna_id)

    def get(self, name: str, default: Any = None) -> Any:
        for item in self:
            if getattr(item, "name", None) == name:
                return item
        return default


class _FakeLegacyPoint:
    def __init__(
        self,
        co: tuple,
        pressure: float = 1.0,
        strength: float = 0.9,
        delta_time: float = 0.01,
        select: bool = False,
        vertex_color: tuple = (0.0, 0.0, 0.0, 0.0),
        uv_factor: float = 0.5,
        uv_rotation: float = 0.0,
    ):
        self.co = co
        self.pressure = pressure
        self.strength = strength
        self.delta_time = delta_time
        self.select = select
        self.vertex_color = vertex_color
        self.uv_factor = uv_factor
        self.uv_rotation = uv_rotation


class _FakeLegacyStroke:
    def __init__(
        self,
        points: List[_FakeLegacyPoint],
        *,
        material_index: int = 0,
        use_cyclic: bool = False,
        display_mode: str = "3DSPACE",
        line_width: int = 12,
        hardness: float = 1.0,
        select: bool = False,
    ):
        self.points = points
        self.material_index = material_index
        self.use_cyclic = use_cyclic
        self.display_mode = display_mode
        self.line_width = line_width
        self.hardness = hardness
        self.select = select


class _FakeLegacyFrame:
    def __init__(
        self,
        frame_number: int,
        strokes: List[_FakeLegacyStroke],
        *,
        keyframe_type: str = "KEYFRAME",
        select: bool = False,
    ):
        self.frame_number = frame_number
        self.strokes = strokes
        self.keyframe_type = keyframe_type
        self.select = select


class _FakeLegacyLayer:
    def __init__(
        self,
        info: str,
        frames: List[_FakeLegacyFrame],
        *,
        active_frame: Any = None,
        hide: bool = False,
        lock: bool = False,
        opacity: float = 1.0,
        blend_mode: str = "REGULAR",
        use_masks: bool = False,
        mask_layers: Optional[List[_FakeMaskLayer]] = None,
        use_onion_skinning: bool = True,
    ):
        self.info = info
        self.frames = frames
        self.active_frame = active_frame if active_frame is not None else (frames[0] if frames else None)
        self.hide = hide
        self.lock = lock
        self.opacity = opacity
        self.blend_mode = blend_mode
        self.use_masks = use_masks
        self.mask_layers = mask_layers or []
        self.use_onion_skinning = use_onion_skinning
        self.use_lights = True
        self.pass_index = 0
        self.channel_color = (0.2, 0.4, 0.8)
        self.select = False
        self.parent = None
        self.parent_bone = ""


class _FakeV3Point:
    def __init__(
        self,
        position: tuple,
        radius: float = 0.02,
        opacity: float = 1.0,
        rotation: float = 0.0,
        delta_time: float = 0.02,
        select: bool = False,
        vertex_color: tuple = (1.0, 0.2, 0.1, 1.0),
    ):
        self.position = position
        self.radius = radius
        self.opacity = opacity
        self.rotation = rotation
        self.delta_time = delta_time
        self.select = select
        self.vertex_color = vertex_color


class _FakeV3Stroke:
    def __init__(
        self,
        points: List[_FakeV3Point],
        *,
        material_index: int = 1,
        cyclic: bool = True,
        curve_type: str = "POLY",
        hide_stroke: bool = False,
        select: bool = True,
        start_cap: str = "ROUND",
        end_cap: str = "FLAT",
        softness: float = 0.1,
        fill_opacity: float = 0.8,
        fill_color: tuple = (0.1, 0.2, 0.3, 1.0),
    ):
        self.points = points
        self.material_index = material_index
        self.cyclic = cyclic
        self.curve_type = curve_type
        self.hide_stroke = hide_stroke
        self.select = select
        self.start_cap = start_cap
        self.end_cap = end_cap
        self.softness = softness
        self.fill_opacity = fill_opacity
        self.fill_color = fill_color


class _FakeV3Drawing:
    def __init__(
        self,
        strokes: List[_FakeV3Stroke],
        attributes: Optional[List[_FakeAttribute]] = None,
        color_attributes: Optional[List[_FakeAttribute]] = None,
    ):
        self.strokes = strokes
        self.attributes = attributes or []
        self.color_attributes = color_attributes or []


class _FakeV3Frame:
    def __init__(
        self,
        frame_number: int,
        drawing: _FakeV3Drawing,
        *,
        keyframe_type: str = "BREAKDOWN",
        select: bool = True,
    ):
        self.frame_number = frame_number
        self.drawing = drawing
        self.keyframe_type = keyframe_type
        self.select = select


class _FakeLayerGroup:
    def __init__(
        self,
        name: str,
        *,
        children: Optional[List[Any]] = None,
        parent_group: Any = None,
        color_tag: str = "COLOR1",
        is_expanded: bool = True,
    ):
        self.name = name
        self.hide = False
        self.lock = False
        self.select = False
        self.use_masks = True
        self.use_onion_skinning = True
        self.color_tag = color_tag
        self.is_expanded = is_expanded
        self.parent_group = parent_group
        self.children = children or []


class _FakeV3Layer:
    def __init__(
        self,
        name: str,
        frames: List[_FakeV3Frame],
        *,
        parent_group: Any = None,
        hide: bool = False,
        lock: bool = False,
        lock_frame: bool = True,
        opacity: float = 0.75,
        blend_mode: str = "MULTIPLY",
        use_masks: bool = True,
        mask_layers: Optional[List[_FakeMaskLayer]] = None,
        use_onion_skinning: bool = True,
    ):
        self.name = name
        self.frames = frames
        self.parent_group = parent_group
        self.hide = hide
        self.lock = lock
        self.lock_frame = lock_frame
        self.opacity = opacity
        self.blend_mode = blend_mode
        self.use_masks = use_masks
        self.mask_layers = mask_layers or []
        self.use_onion_skinning = use_onion_skinning
        self.use_lights = False
        self.pass_index = 2
        self.channel_color = (0.9, 0.3, 0.1)
        self.select = True
        self.parent = None
        self.parent_bone = ""
        self.viewlayer_render = True
        self.ignore_locked_materials = False
        self.radius_offset = 0.005
        self.tint_color = (1.0, 0.5, 0.0)
        self.tint_factor = 0.25

    def current_frame(self) -> Any:
        return self.frames[0] if self.frames else None


class _FakeConvertOp:
    def __init__(self, targets: List[str]):
        self._targets = targets
        self.called = False

    def __call__(self, *args: Any, **kwargs: Any) -> None:
        self.called = True
        raise AssertionError("Read-only inspection must never call conversion operators")

    def get_rna_type(self) -> _FakeRnaType:
        return _FakeRnaType("OBJECT_OT_convert", {"target": _FakePropertyMeta(self._targets)})


class _FakeNamespace:
    def __init__(self, attrs: Dict[str, Any], *, lazy_proxy: bool = False):
        self._attrs = attrs
        self._lazy_proxy = lazy_proxy
        for key, value in attrs.items():
            setattr(self, key, value)

    def __getattr__(self, name: str) -> Any:
        if self._lazy_proxy:
            return lambda *args, **kwargs: None
        raise AttributeError(name)

    def __dir__(self) -> List[str]:
        return sorted(self._attrs.keys())


class _FakeGPData:
    def __init__(self, name: str, layers: _FakeNamedCollection, layer_groups: Optional[List[Any]] = None):
        self.name = name
        self.layers = layers
        self.materials = []
        self.onion_factor = 0.5
        self.onion_mode = "RELATIVE"
        self.ghost_before_range = 2
        self.ghost_after_range = 3
        self.use_ghost_custom_colors = True
        self.before_color = (0.1, 0.5, 0.1)
        self.after_color = (0.1, 0.1, 0.8)
        self.use_onion_fade = True
        self.use_onion_loop = False
        self.onion_keyframe_type = "ALL"
        self.stroke_depth_order = "2D"
        if layer_groups is not None:
            self.layer_groups = layer_groups


class _FakeObject:
    def __init__(self, name: str, obj_type: str, data: Any, material_slots: Optional[List[_FakeMaterialSlot]] = None):
        self.name = name
        self.type = obj_type
        self.data = data
        self.material_slots = material_slots or []


def _make_object_class(enum_items: List[str]) -> Any:
    class _FakeObjectType:
        bl_rna = _FakeRnaType("Object", {"type": _FakePropertyMeta(enum_items)})

    return _FakeObjectType


def _make_legacy_bpy() -> types.ModuleType:
    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(version=(3, 6, 12))
    bpy.types = types.SimpleNamespace(Object=_make_object_class(["MESH", "GPENCIL"]))

    frame1 = _FakeLegacyFrame(
        1,
        [
            _FakeLegacyStroke(
                [
                    _FakeLegacyPoint((0.0, 0.0, 0.0), pressure=0.8, strength=1.0),
                    _FakeLegacyPoint((1.0, 0.0, 0.0), pressure=0.6, strength=0.7),
                ],
                material_index=0,
                use_cyclic=True,
                line_width=24,
            ),
            _FakeLegacyStroke(
                [_FakeLegacyPoint((0.0, 1.0, 0.0))],
                material_index=1,
                use_cyclic=False,
            ),
        ],
    )
    frame10 = _FakeLegacyFrame(10, [_FakeLegacyStroke([_FakeLegacyPoint((2.0, 0.0, 0.0))])])
    lines_layer = _FakeLegacyLayer(
        "Lines",
        [frame1, frame10],
        active_frame=frame10,
        mask_layers=[_FakeMaskLayer("MaskA", hide=False, invert=True)],
        use_masks=True,
    )
    gp_data = _FakeGPData("StrokeData", _FakeNamedCollection([lines_layer], active=lines_layer))
    gp_obj = _FakeObject(
        "HeroGP",
        "GPENCIL",
        gp_data,
        [_FakeMaterialSlot("Ink"), _FakeMaterialSlot("Fill")],
    )
    mesh_obj = _FakeObject("Cube", "MESH", types.SimpleNamespace(name="Cube"))

    bpy.data = types.SimpleNamespace(
        grease_pencils=_FakeNamedCollection([gp_data], rna_id="BlendDataGreasePencils"),
        objects=_FakeNamedCollection([mesh_obj, gp_obj]),
    )
    bpy.ops = types.SimpleNamespace(
        object=_FakeNamespace({"convert": _FakeConvertOp(["CURVE", "MESH"])}),
        gpencil=_FakeNamespace({"convert": _FakeConvertOp([]), "layer_add": lambda: None}),
    )
    return bpy


def _make_v3_bpy(include_v3_collection: bool = False) -> types.ModuleType:
    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(version=(5, 2, 3))
    bpy.types = types.SimpleNamespace(Object=_make_object_class(["MESH", "GREASEPENCIL"]))

    pts = [
        _FakeV3Point((0.0, 0.0, 0.0), radius=0.03, opacity=0.9),
        _FakeV3Point((0.5, 0.5, 0.0), radius=0.04, opacity=0.8),
        _FakeV3Point((1.0, 0.0, 0.0), radius=0.02, opacity=0.7),
    ]
    stroke0 = _FakeV3Stroke(pts, material_index=0, cyclic=True, curve_type="CATMULL_ROM")
    stroke1 = _FakeV3Stroke(pts[:2], material_index=1, cyclic=False, curve_type="POLY", hide_stroke=True)
    drawing1 = _FakeV3Drawing(
        [stroke0, stroke1],
        attributes=[
            _FakeAttribute("position", "FLOAT_VECTOR", "POINT", 5),
            _FakeAttribute("curve_type", "INT8", "CURVE", 2),
        ],
        color_attributes=[_FakeAttribute("vertex_color", "BYTE_COLOR", "POINT", 5)],
    )
    frame5 = _FakeV3Frame(5, drawing1, keyframe_type="KEYFRAME")
    grp = _FakeLayerGroup("SketchGroup")
    layer = _FakeV3Layer(
        "InkLayer",
        [frame5],
        parent_group=grp,
        mask_layers=[_FakeMaskLayer("ClipMask", hide=True, invert=False)],
    )
    grp.children.append(layer)

    gp_data = _FakeGPData("V3Data", _FakeNamedCollection([layer], active=layer), layer_groups=[grp])
    gp_obj = _FakeObject("V3Hero", "GREASEPENCIL", gp_data, [_FakeMaterialSlot("V3Ink")])

    data_ns: Dict[str, Any] = {
        "grease_pencils": _FakeNamedCollection([gp_data], rna_id="BlendDataGreasePencilsV3"),
        "objects": _FakeNamedCollection([gp_obj]),
    }
    if include_v3_collection:
        data_ns["grease_pencils_v3"] = _FakeNamedCollection([gp_data], rna_id="BlendDataGreasePencilsV3")
    bpy.data = types.SimpleNamespace(**data_ns)
    bpy.ops = types.SimpleNamespace(
        object=_FakeNamespace({"convert": _FakeConvertOp(["CURVE", "MESH", "GREASEPENCIL"])}),
        # Annotation-only gpencil namespace mirrors Blender 5.x lazy BPyOps proxy.
        gpencil=_FakeNamespace({"annotate": lambda: None, "annotation_add": lambda: None}, lazy_proxy=True),
        grease_pencil=_FakeNamespace({"layer_add": lambda: None, "convert_curve_type": lambda: None}),
    )
    return bpy


def _make_none_bpy() -> types.ModuleType:
    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(version=(2, 79, 0))
    bpy.types = types.SimpleNamespace(Object=_make_object_class(["MESH"]))
    bpy.data = types.SimpleNamespace(objects=_FakeNamedCollection([]))
    bpy.ops = types.SimpleNamespace()
    return bpy


def test_legacy_capabilities_and_listing(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", _make_legacy_bpy())

    caps = gp_ops.get_grease_pencil_capabilities()
    assert caps["success"] is True
    ctx = caps["context"]
    assert ctx["blender_version"] == "3.6.12"
    assert ctx["data_model"] == "legacy_gpencil"
    assert ctx["available_data_models"] == ["legacy_gpencil"]
    assert ctx["layer_groups_supported"] is False
    assert ctx["drawing_attributes_supported"] is False
    assert ctx["conversion_operators"]["legacy_gpencil_convert"]["available"] is True
    assert ctx["conversion_operators"]["v3_convert_curve_type"]["available"] is False
    assert ctx["conversion_operators"]["object_convert"]["targets"] == ["CURVE", "MESH"]
    assert "info" in ctx["supported_read_fields"]["layer"]
    assert "co" in ctx["supported_read_fields"]["point"]

    listed = gp_ops.list_grease_pencil_objects()
    assert listed["success"] is True
    assert listed["context"]["data_model"] == "legacy_gpencil"
    assert listed["context"]["object_count"] == 1
    item = listed["context"]["objects"][0]
    assert item["name"] == "HeroGP"
    assert item["object_type"] == "GPENCIL"
    assert item["data_model"] == "legacy_gpencil"
    assert item["layer_count"] == 1
    assert item["layer_group_count"] == 0
    assert item["material_slot_count"] == 2
    assert item["active_layer_name"] == "Lines"
    assert item["active_layer_name_source"] == "info"
    assert item["active_frame_number"] == 10


def test_legacy_inspect_object_and_layer(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", _make_legacy_bpy())

    obj_res = gp_ops.inspect_grease_pencil_object("HeroGP")
    assert obj_res["success"] is True
    ctx = obj_res["context"]
    assert ctx["data_model"] == "legacy_gpencil"
    assert ctx["object_type"] == "GPENCIL"
    assert ctx["layer_groups"]["supported"] is False
    assert ctx["layer_groups"]["groups"] == []
    assert ctx["onion_skin"]["supported"] is True
    assert ctx["onion_skin"]["settings"]["ghost_before_range"] == 2
    assert ctx["counts"] == {
        "layers": 1,
        "layer_groups": 0,
        "material_slots": 2,
        "frames": 2,
        "strokes": 3,
        "points": 4,
    }
    layer = ctx["layers"][0]
    assert layer["name"] == "Lines"
    assert layer["name_source"] == "info"
    assert layer["is_active"] is True
    assert layer["order_index"] == 0
    assert layer["use_masks"] is True
    assert layer["masks"] == [{"name": "MaskA", "hide": False, "invert": True}]
    assert layer["frame_numbers"] == [1, 10]

    layer_res = gp_ops.inspect_grease_pencil_layer("HeroGP", "Lines", frame_number=1)
    assert layer_res["success"] is True
    lctx = layer_res["context"]
    assert lctx["data_model"] == "legacy_gpencil"
    assert lctx["counts"] == {"frames": 1, "strokes": 2, "points": 3}
    frame = lctx["frames"][0]
    assert frame["stroke_storage"] == "frame.strokes"
    assert frame["drawing_attributes"]["supported"] is False
    stroke0 = frame["strokes"][0]
    assert stroke0["use_cyclic"] is True
    assert stroke0["line_width"] == 24
    assert stroke0["points"]["samples"][0]["co"] == [0.0, 0.0, 0.0]
    assert stroke0["points"]["samples"][0]["strength"] == 1.0


def test_v3_capabilities_and_annotation_guard(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", _make_v3_bpy(include_v3_collection=True))

    caps = gp_ops.get_grease_pencil_capabilities()
    assert caps["success"] is True
    ctx = caps["context"]
    assert ctx["blender_version"] == "5.2.3"
    assert ctx["data_model"] == "grease_pencil_v3"
    assert ctx["available_data_models"] == ["grease_pencil_v3"]
    assert ctx["layer_groups_supported"] is True
    assert ctx["drawing_attributes_supported"] is True
    # Annotation-only bpy.ops.gpencil must not report legacy object conversion ops.
    assert ctx["conversion_operators"]["legacy_gpencil_convert"]["available"] is False
    assert ctx["conversion_operators"]["namespaces"]["bpy_ops_gpencil_present"] is True
    assert ctx["conversion_operators"]["namespaces"]["bpy_ops_gpencil_has_object_ops"] is False
    assert ctx["conversion_operators"]["v3_convert_curve_type"]["available"] is True
    assert "GREASEPENCIL" in ctx["conversion_operators"]["object_convert"]["targets"]
    assert "position" in ctx["supported_read_fields"]["point"]
    assert "name" in ctx["supported_read_fields"]["layer"]


def test_v3_inspect_object_layer_and_bounds(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", _make_v3_bpy())

    listed = gp_ops.list_grease_pencil_objects()
    assert listed["success"] is True
    item = listed["context"]["objects"][0]
    assert item["object_type"] == "GREASEPENCIL"
    assert item["data_model"] == "grease_pencil_v3"
    assert item["layer_group_count"] == 1
    assert item["active_layer_name"] == "InkLayer"
    assert item["active_layer_name_source"] == "name"
    assert item["active_frame_number"] == 5

    obj_res = gp_ops.inspect_grease_pencil_object("V3Hero")
    assert obj_res["success"] is True
    ctx = obj_res["context"]
    assert ctx["data_model"] == "grease_pencil_v3"
    assert ctx["layer_groups"]["supported"] is True
    assert ctx["layer_groups"]["groups"][0]["name"] == "SketchGroup"
    assert ctx["layer_groups"]["groups"][0]["children"] == ["InkLayer"]
    assert ctx["counts"] == {
        "layers": 1,
        "layer_groups": 1,
        "material_slots": 1,
        "frames": 1,
        "strokes": 2,
        "points": 5,
    }
    assert ctx["layers"][0]["parent_group"] == "SketchGroup"
    assert ctx["layers"][0]["lock_frame"] is True
    assert ctx["layers"][0]["name_source"] == "name"

    bounded = gp_ops.inspect_grease_pencil_layer(
        "V3Hero",
        "InkLayer",
        max_strokes=1,
        max_points_per_stroke=2,
        include_points=True,
    )
    assert bounded["success"] is True
    frame = bounded["context"]["frames"][0]
    assert frame["stroke_storage"] == "frame.drawing.strokes"
    assert frame["stroke_count"] == 2
    assert frame["returned_stroke_count"] == 1
    assert frame["strokes_truncated"] is True
    assert frame["drawing_attributes"]["supported"] is True
    assert [a["name"] for a in frame["drawing_attributes"]["attributes"]] == ["position", "curve_type"]
    assert [a["name"] for a in frame["drawing_attributes"]["color_attributes"]] == ["vertex_color"]
    stroke0 = frame["strokes"][0]
    assert stroke0["cyclic"] is True
    assert stroke0["curve_type"] == "CATMULL_ROM"
    assert stroke0["points"]["total_points"] == 3
    assert stroke0["points"]["returned_points"] == 2
    assert stroke0["points"]["truncated"] is True
    assert stroke0["points"]["samples"][0]["position"] == [0.0, 0.0, 0.0]
    assert stroke0["points"]["samples"][0]["opacity"] == 0.9

    no_pts = gp_ops.inspect_grease_pencil_layer("V3Hero", "InkLayer", include_points=False)
    assert no_pts["success"] is True
    assert no_pts["context"]["frames"][0]["strokes"][0]["points"]["samples"] == []
    assert no_pts["context"]["frames"][0]["strokes"][0]["points"]["truncated"] is True


def test_none_host_and_error_paths(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", _make_none_bpy())

    caps = gp_ops.get_grease_pencil_capabilities()
    assert caps["success"] is True
    assert caps["context"]["data_model"] == "none"
    assert caps["context"]["available_data_models"] == []
    assert caps["context"]["conversion_operators"]["any_available"] is False

    listed = gp_ops.list_grease_pencil_objects()
    assert listed["success"] is True
    assert listed["context"]["data_model"] == "none"
    assert listed["context"]["objects"] == []

    monkeypatch.setitem(sys.modules, "bpy", _make_legacy_bpy())

    missing_obj = gp_ops.inspect_grease_pencil_object("DoesNotExist")
    assert missing_obj["success"] is False
    assert missing_obj["context"]["data_model"] == "legacy_gpencil"

    wrong_type = gp_ops.inspect_grease_pencil_object("Cube")
    assert wrong_type["success"] is False
    assert wrong_type["context"]["object_type"] == "MESH"

    missing_layer = gp_ops.inspect_grease_pencil_layer("HeroGP", "NoSuchLayer")
    assert missing_layer["success"] is False
    assert missing_layer["context"]["data_model"] == "legacy_gpencil"

    missing_frame = gp_ops.inspect_grease_pencil_layer("HeroGP", "Lines", frame_number=999)
    assert missing_frame["success"] is False
    assert missing_frame["context"]["frame_number"] == 999


class _CountingSequence:
    """Sequence double with __len__ that counts iteration and yielded items."""

    def __init__(self, items: List[Any]):
        self._items = list(items)
        self.iter_count = 0
        self.yielded_count = 0

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self):
        self.iter_count += 1
        for item in self._items:
            self.yielded_count += 1
            yield item


def _make_v3_45_bpy_without_group_children(*, empty_group_with_attr: bool = False) -> types.ModuleType:
    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(version=(4, 5, 13))
    bpy.types = types.SimpleNamespace(Object=_make_object_class(["MESH", "GREASEPENCIL"]))

    pts = [_FakeV3Point((0.0, 0.0, 0.0))]
    frame1 = _FakeV3Frame(1, _FakeV3Drawing([_FakeV3Stroke(pts)]))

    class _Fake45LayerGroup:
        def __init__(self, name: str):
            self.name = name
            self.hide = False
            self.lock = False
            self.select = False
            self.use_masks = False
            self.use_onion_skinning = True
            self.color_tag = "NONE"
            self.is_expanded = True
            self.parent_group = None

    if empty_group_with_attr:
        grp: Any = _FakeLayerGroup("EmptyGroup", children=[])
    else:
        grp = _Fake45LayerGroup("SketchGroup")

    layer = _FakeV3Layer("InkLayer", [frame1], parent_group=None if empty_group_with_attr else grp)
    gp_data = _FakeGPData("V3Data45", _FakeNamedCollection([layer], active=layer), layer_groups=[grp])
    gp_obj = _FakeObject("V3Hero45", "GREASEPENCIL", gp_data)

    bpy.data = types.SimpleNamespace(
        grease_pencils=_FakeNamedCollection([gp_data], rna_id="BlendDataGreasePencilsV3"),
        objects=_FakeNamedCollection([gp_obj]),
    )
    bpy.ops = types.SimpleNamespace(
        object=_FakeNamespace({"convert": _FakeConvertOp(["CURVE", "MESH"])}),
        grease_pencil=_FakeNamespace({"layer_add": lambda: None}),
    )
    return bpy


def test_supported_read_fields_match_actual_output(monkeypatch):
    # Legacy GPencil
    monkeypatch.setitem(sys.modules, "bpy", _make_legacy_bpy())
    legacy_caps = gp_ops.get_grease_pencil_capabilities()["context"]["supported_read_fields"]
    legacy_layer = gp_ops.inspect_grease_pencil_layer("HeroGP", "Lines", frame_number=1)["context"]
    legacy_stroke = legacy_layer["frames"][0]["strokes"][0]
    legacy_point = legacy_stroke["points"]["samples"][0]
    assert set(legacy_caps["stroke"]).issubset(set(legacy_stroke.keys()))
    assert set(legacy_caps["point"]).issubset(set(legacy_point.keys()))

    # Grease Pencil v3
    monkeypatch.setitem(sys.modules, "bpy", _make_v3_bpy())
    v3_caps = gp_ops.get_grease_pencil_capabilities()["context"]["supported_read_fields"]
    v3_obj = gp_ops.inspect_grease_pencil_object("V3Hero")["context"]
    v3_group = v3_obj["layer_groups"]["groups"][0]
    v3_layer = gp_ops.inspect_grease_pencil_layer("V3Hero", "InkLayer", frame_number=5)["context"]
    v3_stroke = v3_layer["frames"][0]["strokes"][0]
    v3_point = v3_stroke["points"]["samples"][0]

    assert set(v3_caps["layer_group"]).issubset(set(v3_group.keys()))
    assert set(v3_caps["stroke"]).issubset(set(v3_stroke.keys()))
    assert set(v3_caps["point"]).issubset(set(v3_point.keys()))
    for unimplemented in ("aspect_ratio", "time_start"):
        assert unimplemented not in v3_caps["stroke"]
    for unimplemented in ("handle_left", "handle_right"):
        assert unimplemented not in v3_caps["point"]


def test_v3_blender_45_layer_group_without_children_reports_none(monkeypatch):
    monkeypatch.setitem(sys.modules, "bpy", _make_v3_45_bpy_without_group_children(empty_group_with_attr=False))
    res = gp_ops.inspect_grease_pencil_object("V3Hero45")
    assert res["success"] is True
    ctx = res["context"]
    assert ctx["layer_groups"]["supported"] is True
    assert ctx["layer_groups"]["groups"][0]["name"] == "SketchGroup"
    assert ctx["layer_groups"]["groups"][0]["children"] is None
    assert ctx["layers"][0]["parent_group"] == "SketchGroup"

    # A group that exposes .children=[] (Blender 5.1+) still reports [].
    monkeypatch.setitem(sys.modules, "bpy", _make_v3_45_bpy_without_group_children(empty_group_with_attr=True))
    empty_res = gp_ops.inspect_grease_pencil_object("V3Hero45")
    assert empty_res["success"] is True
    assert empty_res["context"]["layer_groups"]["groups"][0]["children"] == []


def test_bounded_point_and_stroke_reading_avoids_full_iteration(monkeypatch):
    pts_seq = _CountingSequence([_FakeV3Point((float(i), 0.0, 0.0)) for i in range(10)])
    pts_seq_2 = _CountingSequence([_FakeV3Point((float(i), 1.0, 0.0)) for i in range(5)])
    strokes_seq = _CountingSequence([_FakeV3Stroke(pts_seq), _FakeV3Stroke(pts_seq_2)])

    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(version=(5, 2, 3))
    bpy.types = types.SimpleNamespace(Object=_make_object_class(["GREASEPENCIL"]))
    frame = _FakeV3Frame(1, _FakeV3Drawing(strokes_seq))
    layer = _FakeV3Layer("DenseLayer", [frame])
    gp_data = _FakeGPData("DenseData", _FakeNamedCollection([layer], active=layer), layer_groups=[])
    bpy.data = types.SimpleNamespace(
        grease_pencils=_FakeNamedCollection([gp_data], rna_id="BlendDataGreasePencilsV3"),
        objects=_FakeNamedCollection([_FakeObject("DenseGP", "GREASEPENCIL", gp_data)]),
    )
    bpy.ops = types.SimpleNamespace()
    monkeypatch.setitem(sys.modules, "bpy", bpy)

    # include_points=False must never iterate stroke.points.
    res_no_pts = gp_ops.inspect_grease_pencil_layer("DenseGP", "DenseLayer", include_points=False)
    assert res_no_pts["success"] is True
    assert pts_seq.iter_count == 0
    assert pts_seq.yielded_count == 0
    assert pts_seq_2.iter_count == 0
    assert res_no_pts["context"]["layer"]["stroke_count"] == 2
    assert res_no_pts["context"]["layer"]["point_count"] == 15
    assert res_no_pts["context"]["frames"][0]["strokes"][0]["point_count"] == 10
    assert res_no_pts["context"]["frames"][0]["strokes"][0]["points"]["truncated"] is True
    # Only one pass over strokes_seq when frame_number is omitted.
    assert strokes_seq.iter_count == 2  # 1 for point_total sum, 1 for islice(strokes_seq, max_strokes)

    # max_points_per_stroke=0 must never iterate stroke.points.
    res_zero_pts = gp_ops.inspect_grease_pencil_layer(
        "DenseGP", "DenseLayer", include_points=True, max_points_per_stroke=0
    )
    assert res_zero_pts["success"] is True
    assert pts_seq.iter_count == 0
    assert pts_seq.yielded_count == 0
    assert res_zero_pts["context"]["frames"][0]["strokes"][0]["points"]["returned_points"] == 0
    assert res_zero_pts["context"]["frames"][0]["strokes"][0]["points"]["truncated"] is True

    # max_strokes=0 must not call _extract_stroke_summary or iterate points.
    strokes_seq.iter_count = 0
    res_zero_strokes = gp_ops.inspect_grease_pencil_layer("DenseGP", "DenseLayer", max_strokes=0)
    assert res_zero_strokes["success"] is True
    assert pts_seq.iter_count == 0
    assert res_zero_strokes["context"]["frames"][0]["strokes"] == []
    assert res_zero_strokes["context"]["frames"][0]["strokes_truncated"] is True
    assert strokes_seq.iter_count == 1  # only point_total sum, no islice pass

    # max_points_per_stroke=2 with max_strokes=1 must yield only 2 points from stroke 0 and never touch stroke 1.
    pts_seq.iter_count = 0
    pts_seq.yielded_count = 0
    pts_seq_2.iter_count = 0
    res_partial = gp_ops.inspect_grease_pencil_layer(
        "DenseGP",
        "DenseLayer",
        max_strokes=1,
        max_points_per_stroke=2,
        include_points=True,
    )
    assert res_partial["success"] is True
    assert pts_seq.iter_count == 1
    assert pts_seq.yielded_count == 2
    assert pts_seq_2.iter_count == 0
    s0 = res_partial["context"]["frames"][0]["strokes"][0]
    assert s0["points"]["total_points"] == 10
    assert s0["points"]["returned_points"] == 2
    assert s0["points"]["truncated"] is True


def test_none_frame_number_handled_without_type_error(monkeypatch):
    bpy = _make_legacy_bpy()
    gp_obj = bpy.data.objects[1]
    layer = gp_obj.data.layers[0]
    none_frame = _FakeLegacyFrame(None, [_FakeLegacyStroke([_FakeLegacyPoint((0.0, 0.0, 0.0))])])  # type: ignore[arg-type]
    layer.frames.append(none_frame)
    layer.active_frame = none_frame
    monkeypatch.setitem(sys.modules, "bpy", bpy)

    obj_res = gp_ops.inspect_grease_pencil_object("HeroGP")
    assert obj_res["success"] is True
    assert obj_res["context"]["layers"][0]["active_frame_number"] is None

    all_frames = gp_ops.inspect_grease_pencil_layer("HeroGP", "Lines")
    assert all_frames["success"] is True
    assert all_frames["context"]["frames"][-1]["frame_number"] is None

    filtered = gp_ops.inspect_grease_pencil_layer("HeroGP", "Lines", frame_number=1)
    assert filtered["success"] is True
    assert [f["frame_number"] for f in filtered["context"]["frames"]] == [1]
