"""Offline tests for Grease Pencil Slice 2 authoring, mutation, and conversion helpers."""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

from dcc_mcp_blender import _grease_pencil_edit_ops as gp_edit
from dcc_mcp_blender import _grease_pencil_ops as gp_ops


class _NamedCollection(list):
    def get(self, name: str, default: Any = None) -> Any:
        for item in self:
            if getattr(item, "name", None) == name:
                return item
        return default


class _FakeMaterialsDB(_NamedCollection):
    def new(self, name: str) -> Any:
        mat = SimpleNamespace(name=name, is_grease_pencil=False, grease_pencil=None)
        self.append(mat)
        return mat

    def create_gpencil_data(self, mat: Any) -> None:
        mat.is_grease_pencil = True
        mat.grease_pencil = SimpleNamespace(
            show_stroke=True,
            show_fill=False,
            color=(0.0, 0.0, 0.0, 1.0),
            fill_color=(0.5, 0.5, 0.5, 1.0),
        )


class _FakeMaskList(list):
    def add(self, layer: Any) -> Any:
        mask = SimpleNamespace(
            name=getattr(layer, "name", getattr(layer, "info", "")),
            hide=False,
            invert=False,
        )
        self.append(mask)
        return mask

    def remove(self, mask: Any) -> None:
        super().remove(mask)


class _FakeV3Point:
    def __init__(self) -> None:
        self.position = (0.0, 0.0, 0.0)
        self.radius = 0.01
        self.opacity = 1.0
        self.rotation = 0.0
        self.delta_time = 0.0
        self.select = False
        self.vertex_color = (0.0, 0.0, 0.0, 0.0)


class _FakeV3Stroke:
    def __init__(self, point_count: int) -> None:
        self.material_index = 0
        self.cyclic = False
        self.select = False
        self.points = [_FakeV3Point() for _ in range(point_count)]


class _FakeV3Drawing:
    def __init__(self) -> None:
        self.strokes: List[_FakeV3Stroke] = []

    def add_strokes(self, sizes: List[int]) -> None:
        for size in sizes:
            self.strokes.append(_FakeV3Stroke(size))

    def remove_strokes(self, indices: tuple = ()) -> None:
        for idx in sorted(indices, reverse=True):
            self.strokes.pop(idx)


class _FakeV3Frame:
    def __init__(self, frame_number: int) -> None:
        self.frame_number = frame_number
        self.select = False
        self.drawing = _FakeV3Drawing()


class _FakeV3Frames(list):
    def new(self, frame_number: int) -> _FakeV3Frame:
        frame = _FakeV3Frame(int(frame_number))
        self.append(frame)
        return frame

    def copy(self, from_frame_number: int, to_frame_number: int) -> _FakeV3Frame:
        if not isinstance(from_frame_number, int) or not isinstance(to_frame_number, int):
            raise TypeError("GreasePencilFrames.copy requires integer frame numbers")
        src = next((f for f in self if f.frame_number == from_frame_number), None)
        if src is None:
            raise ValueError("Source frame not found")
        dst = self.new(to_frame_number)
        for s_stroke in src.drawing.strokes:
            dst.drawing.add_strokes([len(s_stroke.points)])
        return dst

    def remove(self, frame_number: int) -> None:
        if not isinstance(frame_number, int):
            raise TypeError("GreasePencilFrames.remove requires an integer frame_number")
        target = next((f for f in self if f.frame_number == frame_number), None)
        if target is None:
            raise ValueError("Frame not found")
        super().remove(target)


class _FakeV3Layer:
    def __init__(self, name: str) -> None:
        self.name = name
        self.hide = False
        self.lock = False
        self.opacity = 1.0
        self.blend_mode = "REGULAR"
        self.select = False
        self.use_onion_skinning = True
        self.use_masks = False
        self.mask_layers = _FakeMaskList()
        self.parent_group = None
        self.frames = _FakeV3Frames()

    def current_frame(self) -> Any:
        return self.frames[0] if self.frames else None


class _FakeV3Layers(list):
    def __init__(self) -> None:
        super().__init__()
        self.active = None

    def new(self, name: str, set_active: bool = True) -> _FakeV3Layer:
        layer = _FakeV3Layer(name)
        self.append(layer)
        if set_active:
            self.active = layer
        return layer

    def move(self, layer: _FakeV3Layer, type: str = "UP") -> None:
        idx = self.index(layer)
        if type == "UP" and idx < len(self) - 1:
            self[idx], self[idx + 1] = self[idx + 1], self[idx]
        elif type == "DOWN" and idx > 0:
            self[idx], self[idx - 1] = self[idx - 1], self[idx]


class _FakeLayerGroup:
    def __init__(self, name: str, parent_group: Any = None) -> None:
        self.name = name
        self._parent_group = parent_group

    @property
    def parent_group(self) -> Any:
        return self._parent_group


class _FakeLayerGroups(list):
    def new(self, name: str, parent_group: Any = None) -> Any:
        grp = _FakeLayerGroup(name, parent_group=parent_group)
        self.append(grp)
        return grp


class _FakeLegacyPoint:
    def __init__(self) -> None:
        self.co = (0.0, 0.0, 0.0)
        self.pressure = 1.0
        self.strength = 1.0
        self.delta_time = 0.0
        self.select = False
        self.vertex_color = (0.0, 0.0, 0.0, 0.0)
        self.uv_factor = 0.0
        self.uv_rotation = 0.0


class _FakeLegacyPoints(list):
    def add(self, count: int) -> None:
        for _ in range(count):
            self.append(_FakeLegacyPoint())


class _FakeLegacyStroke:
    def __init__(self) -> None:
        self.material_index = 0
        self.use_cyclic = False
        self.line_width = 10
        self.select = False
        self.points = _FakeLegacyPoints()


class _FakeLegacyStrokes(list):
    def new(self) -> _FakeLegacyStroke:
        stroke = _FakeLegacyStroke()
        self.append(stroke)
        return stroke

    def remove(self, stroke: _FakeLegacyStroke) -> None:
        super().remove(stroke)


class _FakeLegacyFrame:
    def __init__(self, frame_number: int) -> None:
        self.frame_number = frame_number
        self.select = False
        self.strokes = _FakeLegacyStrokes()


class _FakeLegacyFrames(list):
    def new(self, frame_number: int) -> _FakeLegacyFrame:
        frame = _FakeLegacyFrame(frame_number)
        self.append(frame)
        return frame

    def remove(self, frame: _FakeLegacyFrame) -> None:
        super().remove(frame)


class _FakeLegacyLayer:
    def __init__(self, info: str) -> None:
        self.info = info
        self.hide = False
        self.lock = False
        self.opacity = 1.0
        self.blend_mode = "REGULAR"
        self.select = False
        self.use_onion_skinning = True
        self.use_masks = False
        self.mask_layers = _FakeMaskList()
        self.frames = _FakeLegacyFrames()

    @property
    def active_frame(self) -> Any:
        return self.frames[0] if self.frames else None


class _FakeLegacyLayers(list):
    def __init__(self) -> None:
        super().__init__()
        self.active = None

    def new(self, name: str, set_active: bool = True) -> _FakeLegacyLayer:
        layer = _FakeLegacyLayer(name)
        self.append(layer)
        if set_active:
            self.active = layer
        return layer


class _AnnotationOnlyProxy:
    """Mimics Blender 5.x bpy.ops.gpencil lazy proxy: getattr succeeds, dir() lacks convert."""

    def __getattr__(self, _name: str) -> Any:
        return lambda **_kw: {"FINISHED"}

    def __dir__(self) -> List[str]:
        return ["annotate", "annotation_add"]


class _EmptyObjectOps:
    def __dir__(self) -> List[str]:
        return []


class _ConvertObjectOps:
    def __init__(self, targets: List[str]) -> None:
        self._targets = targets
        self.calls: List[Dict[str, Any]] = []

    def __dir__(self) -> List[str]:
        return ["convert"]

    def convert(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return {"FINISHED"}


def _make_fake_bpy(model: str, *, object_ops: Any = None, gpencil_ops: Any = None) -> types.ModuleType:
    bpy = types.ModuleType("bpy")
    if model == "v3":
        bpy.app = SimpleNamespace(version=(5, 2, 1))
        enum_id = "GREASEPENCIL"
        gp_rna = "BlendDataGreasePencilsV3"
    elif model == "legacy":
        bpy.app = SimpleNamespace(version=(3, 6, 0))
        enum_id = "GPENCIL"
        gp_rna = "BlendDataGreasePencils"
    else:
        bpy.app = SimpleNamespace(version=(2, 79, 0))
        enum_id = None
        gp_rna = None

    enum_items = [SimpleNamespace(identifier=enum_id)] if enum_id else []
    bpy.types = SimpleNamespace(
        Object=SimpleNamespace(bl_rna=SimpleNamespace(properties={"type": SimpleNamespace(enum_items=enum_items)}))
    )

    objects = _NamedCollection()
    materials = _FakeMaterialsDB()
    scene_coll_objs = []

    def _new_obj(name: str, data: Any) -> Any:
        obj = SimpleNamespace(
            name=name,
            type=enum_id,
            data=data,
            location=(0.0, 0.0, 0.0),
            select_set=lambda _val: None,
        )
        objects.append(obj)
        return obj

    objects.new = _new_obj

    class _GPColl(_NamedCollection):
        def __init__(self) -> None:
            super().__init__()
            self.bl_rna = SimpleNamespace(identifier=gp_rna)

        def new(self, name: str) -> Any:
            if model == "v3":
                db = SimpleNamespace(
                    name=name,
                    layers=_FakeV3Layers(),
                    layer_groups=_FakeLayerGroups(),
                    materials=[],
                    onion_factor=0.5,
                    onion_mode="RELATIVE",
                    ghost_before_range=1,
                    ghost_after_range=1,
                    use_onion_fade=True,
                    use_onion_loop=False,
                    use_ghost_custom_colors=False,
                    before_color=(0.1, 0.5, 0.9),
                    after_color=(0.9, 0.2, 0.2),
                )
            else:
                db = SimpleNamespace(
                    name=name,
                    layers=_FakeLegacyLayers(),
                    materials=[],
                    onion_factor=0.5,
                    onion_mode="RELATIVE",
                    ghost_before_range=1,
                    ghost_after_range=1,
                    use_onion_fade=True,
                    use_onion_loop=False,
                    use_ghost_custom_colors=False,
                    before_color=(0.1, 0.5, 0.9),
                    after_color=(0.9, 0.2, 0.2),
                )
            self.append(db)
            return db

    scene_coll = SimpleNamespace(objects=SimpleNamespace(link=lambda o: scene_coll_objs.append(o)))
    bpy.data = SimpleNamespace(
        objects=objects,
        materials=materials,
        collections=_NamedCollection(),
        grease_pencils=_GPColl() if gp_rna else None,
    )
    bpy.context = SimpleNamespace(
        scene=SimpleNamespace(collection=scene_coll, frame_set=lambda _f: None),
        view_layer=SimpleNamespace(objects=SimpleNamespace(active=None)),
    )
    bpy.ops = SimpleNamespace(
        object=object_ops if object_ops is not None else _EmptyObjectOps(),
        gpencil=gpencil_ops if gpencil_ops is not None else _AnnotationOnlyProxy(),
        grease_pencil=SimpleNamespace(),
    )
    return bpy


def test_v3_end_to_end_authoring_and_conversion_guards(monkeypatch: pytest.MonkeyPatch):
    bpy = _make_fake_bpy("v3", object_ops=_EmptyObjectOps(), gpencil_ops=_AnnotationOnlyProxy())
    monkeypatch.setitem(sys.modules, "bpy", bpy)

    created = gp_edit.create_grease_pencil_object("HeroGP", location=[1.0, 2.0, 3.0])
    assert created["success"] is True
    assert created["context"]["data_model"] == gp_ops.DATA_MODEL_V3
    assert created["context"]["object_count"] == 1
    assert created["context"]["layer_count"] == 1
    assert created["context"]["frame_count"] == 1

    grp = gp_edit.create_grease_pencil_layer_group("HeroGP", "MainGroup")
    assert grp["success"] is True
    assert grp["context"]["layer_group_count"] == 1

    lyr = gp_edit.create_grease_pencil_layer("HeroGP", "Ink", layer_group="MainGroup")
    assert lyr["success"] is True
    assert lyr["context"]["layer_count"] == 2
    assert lyr["context"]["parent_group"] == "MainGroup"

    upd = gp_edit.update_grease_pencil_layer(
        "HeroGP",
        "Ink",
        hide=True,
        opacity=0.6,
        use_onion_skinning=False,
        move="DOWN",
        add_mask_layer="Lines",
    )
    assert upd["success"] is True
    assert "add_mask_layer" in upd["context"]["updated_fields"]

    inv = gp_edit.update_grease_pencil_layer("HeroGP", "Ink", invert_mask_layer="Lines", mask_invert=True)
    assert inv["success"] is True

    frm = gp_edit.manage_grease_pencil_frame("HeroGP", "Ink", "create", 1)
    assert frm["success"] is True
    assert frm["context"]["frame_count"] == 2

    # Bounded point rejection
    too_many = gp_edit.add_grease_pencil_stroke("HeroGP", "Ink", [{"position": [0, 0, 0]}] * 1025)
    assert too_many["success"] is False

    added = gp_edit.add_grease_pencil_stroke(
        "HeroGP",
        "Ink",
        [{"position": [0, 0, 0], "radius": 0.02, "opacity": 0.8}, {"position": [1, 0, 0]}],
        frame_number=1,
        cyclic=True,
    )
    assert added["success"] is True
    assert added["context"]["stroke_count"] == 1
    assert added["context"]["point_count"] == 2

    edited = gp_edit.edit_grease_pencil_stroke(
        "HeroGP",
        "Ink",
        0,
        frame_number=1,
        cyclic=False,
        point_updates=[{"index": 0, "position": [0.5, 0.5, 0.0], "opacity": 0.4}],
    )
    assert edited["success"] is True
    assert edited["context"]["edited_point_count"] == 1

    dup = gp_edit.duplicate_grease_pencil_stroke("HeroGP", "Ink", 0, frame_number=1)
    assert dup["success"] is True
    assert dup["context"]["stroke_count"] == 2
    assert dup["context"]["point_count"] == 4

    # Delete guards fail closed
    no_del = gp_edit.delete_grease_pencil_stroke("HeroGP", "Ink", 1, frame_number=1)
    assert no_del["success"] is False
    assert no_del["context"]["data_model"] == gp_ops.DATA_MODEL_V3

    yes_del = gp_edit.delete_grease_pencil_stroke("HeroGP", "Ink", 1, frame_number=1, confirm_delete=True)
    assert yes_del["success"] is True
    assert yes_del["context"]["stroke_count"] == 1

    mat = gp_edit.assign_grease_pencil_material(
        "HeroGP",
        "InkMat",
        show_stroke=True,
        show_fill=True,
        stroke_color=[0.0, 0.0, 0.0, 1.0],
        fill_color=[1.0, 0.0, 0.0, 1.0],
        layer_name="Ink",
        frame_number=1,
        stroke_index=0,
    )
    assert mat["success"] is True
    assert mat["context"]["assigned_to_stroke"] is True

    onion = gp_edit.configure_grease_pencil_onion_skin(
        "HeroGP",
        onion_factor=0.75,
        ghost_before_range=2,
        ghost_after_range=3,
        use_onion_fade=False,
    )
    assert onion["success"] is True
    assert onion["context"]["onion_skin"]["settings"]["onion_factor"] == 0.75

    # Annotation-only bpy.ops.gpencil proxy must NEVER pass dir() check
    conv_fail = gp_edit.convert_grease_pencil("HeroGP", "MESH")
    assert conv_fail["success"] is False
    assert conv_fail["context"]["data_model"] == gp_ops.DATA_MODEL_V3
    assert conv_fail["context"]["exposed_operators"] == []

    # Frame delete fails closed without confirm_delete
    no_fdel = gp_edit.manage_grease_pencil_frame("HeroGP", "Ink", "delete", 1)
    assert no_fdel["success"] is False
    yes_fdel = gp_edit.manage_grease_pencil_frame("HeroGP", "Ink", "delete", 1, confirm_delete=True)
    assert yes_fdel["success"] is True
    assert yes_fdel["context"]["frame_count"] == 1


def test_legacy_gpencil_rejects_v3_only_and_supports_convert(monkeypatch: pytest.MonkeyPatch):
    conv_ops = _ConvertObjectOps(["MESH", "CURVE"])
    bpy = _make_fake_bpy("legacy", object_ops=conv_ops)
    monkeypatch.setitem(sys.modules, "bpy", bpy)

    created = gp_edit.create_grease_pencil_object("LegacyGP")
    assert created["success"] is True
    assert created["context"]["data_model"] == gp_ops.DATA_MODEL_LEGACY

    grp = gp_edit.create_grease_pencil_layer_group("LegacyGP", "NoGroups")
    assert grp["success"] is False
    assert grp["context"]["data_model"] == gp_ops.DATA_MODEL_LEGACY

    lyr_err = gp_edit.create_grease_pencil_layer("LegacyGP", "Bad", layer_group="NoGroups")
    assert lyr_err["success"] is False
    assert lyr_err["context"]["data_model"] == gp_ops.DATA_MODEL_LEGACY

    added = gp_edit.add_grease_pencil_stroke(
        "LegacyGP",
        "Lines",
        [{"co": [0, 0, 0], "pressure": 0.9, "strength": 0.7}],
        cyclic=True,
        line_width=20,
    )
    assert added["success"] is True
    assert added["context"]["stroke_count"] == 1
    assert added["context"]["point_count"] == 1

    conv = gp_edit.convert_grease_pencil("LegacyGP", "CURVE", keep_original=True)
    assert conv["success"] is True
    assert conv["context"]["used_operator"] == "bpy.ops.object.convert"
    assert conv_ops.calls == [{"target": "CURVE", "keep_original": True}]


def test_none_host_fails_explicitly(monkeypatch: pytest.MonkeyPatch):
    bpy = _make_fake_bpy("none")
    monkeypatch.setitem(sys.modules, "bpy", bpy)

    res = gp_edit.create_grease_pencil_object("Nope")
    assert res["success"] is False
    assert res["context"]["data_model"] == gp_ops.DATA_MODEL_NONE


def test_v3_nested_group_frame_duplicate_atomic_validation_and_existing_material(monkeypatch: pytest.MonkeyPatch):
    bpy = _make_fake_bpy("v3", object_ops=_EmptyObjectOps(), gpencil_ops=_AnnotationOnlyProxy())
    monkeypatch.setitem(sys.modules, "bpy", bpy)

    assert gp_edit.create_grease_pencil_object("NestGP")["success"] is True
    assert gp_edit.create_grease_pencil_layer_group("NestGP", "Parent")["success"] is True
    nested = gp_edit.create_grease_pencil_layer_group("NestGP", "Child", parent_group="Parent")
    assert nested["success"] is True
    assert nested["context"]["layer_group_count"] == 2
    assert nested["context"]["parent_group"] == "Parent"

    # Atomic validation: invalid point value leaves stroke_count unchanged
    bad_add = gp_edit.add_grease_pencil_stroke("NestGP", "Lines", [{"position": [0, 0, 0], "radius": "bad"}])
    assert bad_add["success"] is False
    assert gp_ops.inspect_grease_pencil_object("NestGP")["context"]["layers"][0]["stroke_count"] == 0

    good_add = gp_edit.add_grease_pencil_stroke(
        "NestGP",
        "Lines",
        [{"position": [0, 0, 0], "radius": 0.02}, {"position": [1, 0, 0], "radius": 0.02}],
        frame_number=1,
    )
    assert good_add["success"] is True

    # Atomic edit validation: bad second update does not mutate stroke cyclic or point 0
    bad_edit = gp_edit.edit_grease_pencil_stroke(
        "NestGP",
        "Lines",
        0,
        frame_number=1,
        cyclic=True,
        point_updates=[
            {"index": 0, "position": [9, 9, 9]},
            {"index": 99, "position": [0, 0, 0]},
        ],
    )
    assert bad_edit["success"] is False
    stroke = bpy.data.objects.get("NestGP").data.layers[0].frames[0].drawing.strokes[0]
    assert stroke.cyclic is False
    assert stroke.points[0].position == (0.0, 0.0, 0.0)

    # v3 integer-based frame duplicate & delete
    dup_f = gp_edit.manage_grease_pencil_frame("NestGP", "Lines", "duplicate", 1, target_frame_number=5)
    assert dup_f["success"] is True
    assert dup_f["context"]["frame_count"] == 2
    assert dup_f["context"]["stroke_count"] == 2

    del_f = gp_edit.manage_grease_pencil_frame("NestGP", "Lines", "delete", 5, confirm_delete=True)
    assert del_f["success"] is True
    assert del_f["context"]["frame_count"] == 1

    # Reusing an existing non-GP material initializes grease_pencil data
    bpy.data.materials.new(name="PlainMat")
    reused = gp_edit.assign_grease_pencil_material(
        "NestGP",
        "PlainMat",
        show_stroke=True,
        show_fill=True,
        stroke_color=[0.1, 0.2, 0.3, 1.0],
        fill_color=[0.4, 0.5, 0.6, 1.0],
    )
    assert reused["success"] is True
    assert reused["context"]["material_created"] is False
    mat = bpy.data.materials.get("PlainMat")
    assert mat.grease_pencil is not None
    assert mat.grease_pencil.show_fill is True


def test_convert_isolates_selection_and_checks_finished(monkeypatch: pytest.MonkeyPatch):
    class _TrackingConvertOps:
        def __init__(self, result: set) -> None:
            self._result = result
            self.seen_selected: List[str] = []

        def __dir__(self) -> List[str]:
            return ["convert"]

        def convert(self, **_kwargs: Any) -> Any:
            self.seen_selected = [o.name for o in bpy.context.selected_objects]
            return self._result

    conv_ops = _TrackingConvertOps({"FINISHED"})
    bpy = _make_fake_bpy("v3", object_ops=conv_ops)
    selected_set: List[Any] = []

    def _attach_select(o: Any) -> None:
        o.select_set = lambda val, _o=o: (
            selected_set.append(_o)
            if val and _o not in selected_set
            else (selected_set.remove(_o) if not val and _o in selected_set else None)
        )

    other = SimpleNamespace(name="OtherCurve", type="CURVE", data=None)
    _attach_select(other)
    selected_set.append(other)
    bpy.data.objects.append(other)
    bpy.context.selected_objects = selected_set
    bpy.context.view_layer.objects.active = other
    monkeypatch.setitem(sys.modules, "bpy", bpy)

    assert gp_edit.create_grease_pencil_object("ConvGP")["success"] is True
    target = bpy.data.objects.get("ConvGP")
    _attach_select(target)

    ok = gp_edit.convert_grease_pencil("ConvGP", "MESH")
    assert ok["success"] is True
    assert conv_ops.seen_selected == ["ConvGP"]
    assert ok["context"]["converted_object_type"] == "GREASEPENCIL"
    assert bpy.context.selected_objects == [other]
    assert bpy.context.view_layer.objects.active is other

    conv_ops._result = {"CANCELLED"}
    cancelled = gp_edit.convert_grease_pencil("ConvGP", "MESH")
    assert cancelled["success"] is False
    assert cancelled["context"]["operator_result"] == ["CANCELLED"]
