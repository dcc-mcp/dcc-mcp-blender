"""Contract tests for typed curve, text, metaball, and volume tools (fake host)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import jsonschema
import pytest
import yaml

from tests.conftest import load_and_call

SKILL = Path(__file__).resolve().parents[1] / "src/dcc_mcp_blender/skills/blender-typed-data"


def _tools_doc():
    return yaml.safe_load((SKILL / "tools.yaml").read_text(encoding="utf-8"))["tools"]


def _front_matter():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    return yaml.safe_load(text.split("---", 2)[1])


class FakeCollection(list):
    def get(self, name):
        return next((item for item in self if item.name == name), None)

    def __getitem__(self, item):
        if isinstance(item, str):
            found = self.get(item)
            if found is None:
                raise KeyError(item)
            return found
        return super().__getitem__(item)

    def __contains__(self, item):
        if isinstance(item, str):
            return self.get(item) is not None
        return super().__contains__(item)

    def new(self, name, **kwargs):
        raise AssertionError("unexpected allocation")

    def remove(self, item, **kwargs):
        list.remove(self, item)


class FakeData:
    def __init__(self, name):
        self.name = name
        self.library = None
        self.users = 1
        self.materials = []


class FakeObject:
    def __init__(self, name, obj_type, data):
        self.name = name
        self.type = obj_type
        self.data = data
        self.library = None
        self.users = 1
        self.users_collection = []
        self.hide_viewport = False
        self.hide_render = False
        self.location = [0.0, 0.0, 0.0]
        self.rotation_euler = [0.0, 0.0, 0.0]
        self.scale = [1.0, 1.0, 1.0]
        self.matrix_world = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
        self.dimensions = [1.0, 1.0, 1.0]

    def select_set(self, state):
        host = getattr(self, "_host", None)
        selected = host is not None and self in host.context.selected_objects
        if state and not selected:
            if host is not None:
                host.context.selected_objects.append(self)
        elif not state and selected:
            host.context.selected_objects = [item for item in host.context.selected_objects if item is not self]

    def select_get(self):
        return bool(getattr(self, "_selected", False))


class FakeHost:
    """Minimal bpy double that fails loudly on unexpected host mutation."""

    def __init__(self):
        self.data = SimpleNamespace(
            objects=FakeCollection(),
            curves=FakeCollection(),
            metaballs=FakeCollection(),
            volumes=FakeCollection(),
            fonts=FakeCollection(),
            meshes=FakeCollection(),
            materials=FakeCollection(),
        )
        self.data.objects.data = self.data
        self.context = SimpleNamespace(
            scene=SimpleNamespace(objects=self.data.objects, frame_current=1),
            selected_objects=[],
            mode="OBJECT",
            view_layer=SimpleNamespace(objects=SimpleNamespace(active=None), update=lambda: None),
        )
        self.ops = SimpleNamespace(object=SimpleNamespace(convert=lambda **kwargs: None))


def test_skill_contract_and_search_aliases():
    front = _front_matter()
    dcc = front["metadata"]["dcc-mcp"]
    aliases = {alias.lower() for alias in dcc["search-aliases"]}
    assert {"curve", "spline", "text", "font", "metaball", "volume", "vdb", "convert"} <= aliases

    tools = _tools_doc()
    names = [tool["name"] for tool in tools]
    assert len(names) == len(set(names)) == 13
    read_tools = {tool["name"] for tool in tools if tool["read_only"]}
    assert read_tools == {"inspect_typed_data"}
    for tool in tools:
        jsonschema.Draft7Validator.check_schema(tool["input_schema"])
        jsonschema.Draft7Validator.check_schema(tool["output_schema"])
        assert (SKILL / tool["source_file"]).is_file()
        assert tool["execution"] == "sync" and tool["affinity"] == "main"
        assert tool["read_only"] is tool["annotations"]["read_only_hint"]
        assert tool["destructive"] is tool["annotations"]["destructive_hint"]
        assert tool["idempotent"] is tool["annotations"]["idempotent_hint"]
    for name in names:
        load_and_call(f"blender-typed-data/scripts/{name}.py", FakeHost())


@pytest.mark.parametrize(
    "name,kind,kwargs",
    [
        ("create_curve", "CURVE", {"name": "C", "splines": []}),
        ("create_curve", "CURVE", {"name": "C", "splines": [{"type": "BEZIER", "points": [[0, 0, 0]]}]}),
        (
            "create_curve",
            "CURVE",
            {"name": "C", "splines": [{"type": "NURBS", "order_u": 4, "points": [[0, 0, 0], [1, 0, 0], [2, 0, 0]]}]},
        ),
        (
            "create_curve",
            "CURVE",
            {"name": "C", "dimensions": "2D", "splines": [{"type": "POLY", "points": [[0, 0, 1], [1, 0, 0]]}]},
        ),
        ("create_curve", "CURVE", {"name": "C", "splines": [{"type": "POLY", "points": [[0, 0, 0], [True, 0, 0]]}]}),
        (
            "create_curve",
            "CURVE",
            {"name": "C", "splines": [{"type": "POLY", "points": [[float("nan"), 0, 0], [1, 0, 0]]}]},
        ),
        (
            "create_curve",
            "CURVE",
            {"name": "C", "splines": [{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}], "bevel_depth": -1},
        ),
        ("create_text_data", "FONT", {"name": "T", "body": "bad\x00"}),
        ("create_text_data", "FONT", {"name": "T", "body": "A" * 4097}),
        ("create_text_data", "FONT", {"name": "T", "align_x": "INVALID"}),
        ("create_metaball", "META", {"name": "M", "elements": []}),
        ("create_metaball", "META", {"name": "M", "elements": [{"type": "TUBE", "co": [0, 0, 0]}]}),
        ("create_metaball", "META", {"name": "M", "elements": [{"type": "BALL", "co": [0, 0, 0], "radius": 0}]}),
        ("create_volume", "VOLUME", {"name": "V", "filepath": ""}),
        ("create_volume", "VOLUME", {"name": "V", "display_density": -1}),
        ("create_volume", "VOLUME", {"name": "V", "render_precision": "INVALID"}),
    ],
    ids=[
        "empty-splines",
        "bezier-single-point",
        "nurbs-order-bounds",
        "2d-nonplanar",
        "boolean-coordinate",
        "nonfinite-coordinate",
        "negative-bevel",
        "text-control",
        "text-length",
        "text-align",
        "empty-elements",
        "meta-type",
        "meta-radius",
        "volume-path",
        "volume-density",
        "volume-precision",
    ],
)
def test_invalid_creation_requests_never_allocate(name, kind, kwargs):
    host = FakeHost()
    result = load_and_call(f"blender-typed-data/scripts/{name}.py", host, **kwargs)
    assert result["success"] is False, result
    assert result["error"] == "invalid_arguments", result
    assert host.data.objects == [] and host.data.curves == []
    assert host.data.metaballs == [] and host.data.volumes == []


@pytest.mark.parametrize("stem", ["create_curve", "create_text_data", "create_metaball", "create_volume"])
def test_existing_object_and_orphan_data_names_are_rejected(stem):
    host = FakeHost()
    args = {
        "create_curve": {"splines": [{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}]},
        "create_text_data": {"body": "Text"},
        "create_metaball": {"elements": [{"type": "BALL", "co": [0, 0, 0]}]},
        "create_volume": {},
    }[stem]
    collection_attr = {
        "create_curve": "curves",
        "create_text_data": "curves",
        "create_metaball": "metaballs",
        "create_volume": "volumes",
    }[stem]
    host.data.objects.append(FakeObject("Occupied", "CURVE", FakeData("Occupied")))
    first = load_and_call(f"blender-typed-data/scripts/{stem}.py", host, name="Occupied", **args)
    assert first["success"] is False and first["error"] == "name_exists", first
    host.data.objects.clear()
    getattr(host.data, collection_attr).append(FakeData("Occupied"))
    result = load_and_call(f"blender-typed-data/scripts/{stem}.py", host, name="Occupied", **args)
    assert result["success"] is False and result["error"] == "name_exists", result


def test_read_and_mutation_tools_reject_wrong_object_types():
    host = FakeHost()
    obj = FakeObject("Plain", "MESH", FakeData("PlainMesh"))
    host.data.objects.append(obj)
    for stem in (
        "edit_curve_splines",
        "set_curve_properties",
        "set_text_properties",
        "edit_metaball_elements",
        "set_metaball_properties",
        "set_volume_properties",
        "relink_volume",
        "inspect_typed_data",
        "convert_typed_data",
    ):
        args = {"name": "Plain"}
        if stem == "edit_curve_splines":
            args["splines"] = [{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}]
        elif stem == "edit_metaball_elements":
            args["elements"] = [{"type": "BALL", "co": [0, 0, 0]}]
        elif stem == "relink_volume":
            args["filepath"] = "//x.vdb"
        elif stem == "convert_typed_data":
            args["target"] = "MESH"
        result = load_and_call(f"blender-typed-data/scripts/{stem}.py", host, **args)
        assert result["success"] is False, (stem, result)
        assert "expected one of" in result["message"]


def test_output_is_json_serializable_and_has_object_summary_contract():
    result = load_and_call(
        "blender-typed-data/scripts/convert_typed_data.py",
        FakeHost(),
        name="Missing",
        target="MESH",
    )
    assert json.dumps(result, allow_nan=False)
    assert result["success"] is False


def _schema_for(name):
    return next(tool["input_schema"] for tool in _tools_doc() if tool["name"] == name)


@pytest.mark.parametrize("name", ["create_curve", "edit_curve_splines"])
def test_curve_control_schema_accepts_co_only_and_poly_arrays(name):
    schema = _schema_for(name)
    for points in (
        [{"co": [0, 0, 0]}],
        [[0, 0, 0], [1, 0, 0]],
        [{"co": [0, 0, 0], "radius": 2.0, "tilt": 0.25}],
    ):
        jsonschema.Draft7Validator(schema).validate({"name": "C", "splines": [{"type": "POLY", "points": points}]})
    for bad_points in (
        [{"co": [0, 0, 0], "weight": 2.0}],
        [{"co": [0, 0, 0], "handle_left_type": "VECTOR"}],
        [{"co": [0, 0, 0], "handle_left": [0, 0, 0]}],
        [{"co": [0, 0, 0], "tilt": 400}],
    ):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.Draft7Validator(schema).validate(
                {"name": "C", "splines": [{"type": "POLY", "points": bad_points}]}
            )
    jsonschema.Draft7Validator(schema).validate(
        {"name": "C", "splines": [{"type": "NURBS", "points": [{"co": [0, 0, 0], "weight": 2.0}, {"co": [1, 0, 0]}]}]}
    )
    jsonschema.Draft7Validator(schema).validate(
        {
            "name": "C",
            "splines": [
                {"type": "BEZIER", "points": [{"co": [0, 0, 0], "handle_left_type": "VECTOR"}, {"co": [1, 0, 0]}]}
            ],
        }
    )


def test_fill_mode_schema_and_validator_follow_effective_dimensions():
    create = _schema_for("create_curve")
    edit = _schema_for("edit_curve_splines")
    poly = [{"type": "POLY", "points": [[0, 0, 0], [1, 0, 0]]}]
    for schema in (create, edit):
        jsonschema.Draft7Validator(schema).validate(
            {"name": "C", "dimensions": "2D", "fill_mode": "BOTH", "splines": poly}
        )
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.Draft7Validator(schema).validate(
                {"name": "C", "dimensions": "2D", "fill_mode": "FULL", "splines": poly}
            )
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.Draft7Validator(schema).validate(
                {"name": "C", "dimensions": "3D", "fill_mode": "BOTH", "splines": poly}
            )
    jsonschema.Draft7Validator(create).validate({"name": "C", "fill_mode": "FULL", "splines": poly})
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft7Validator(create).validate({"name": "C", "fill_mode": "BOTH", "splines": poly})
    # Edit and set_curve_properties do not always change dimensions, so omitting it must defer to the
    # existing curve's dimensions rather than forcing the create-time 3D default.
    set_props = _schema_for("set_curve_properties")
    for schema in (edit, set_props):
        for fill_mode in ("NONE", "BACK", "FRONT", "BOTH", "FULL", "HALF"):
            extra = {"splines": poly} if schema is edit else {}
            jsonschema.Draft7Validator(schema).validate({"name": "C", "fill_mode": fill_mode, **extra})
    jsonschema.Draft7Validator(set_props).validate({"name": "C", "dimensions": "2D", "fill_mode": "BOTH"})
    jsonschema.Draft7Validator(set_props).validate({"name": "C", "dimensions": "3D", "fill_mode": "FULL"})
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft7Validator(set_props).validate({"name": "C", "dimensions": "2D", "fill_mode": "FULL"})
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft7Validator(set_props).validate({"name": "C", "dimensions": "3D", "fill_mode": "BOTH"})

    host = FakeHost()
    for kwargs in (
        {"dimensions": "2D", "fill_mode": "FULL"},
        {"fill_mode": "BOTH"},
    ):
        result = load_and_call("blender-typed-data/scripts/create_curve.py", host, name="C", splines=poly, **kwargs)
        assert result["success"] is False and result["error"] == "invalid_arguments", result


def test_metaball_rotation_quaternion_and_native_range_validation():
    from dcc_mcp_blender import _typed_data_ops as ops

    spec = ops._element_spec({"type": "BALL", "co": [0, 0, 0], "rotation": [0.0, 0.0, 0.0]}, "elements[0]")
    assert len(spec["rotation"]) == 4
    assert spec["rotation"] == pytest.approx([1.0, 0.0, 0.0, 0.0])
    for name in ("create_metaball", "edit_metaball_elements"):
        jsonschema.Draft7Validator(_schema_for(name)).validate(
            {"name": "M", "elements": [{"type": "BALL", "co": [0, 0, 0], "rotation": [0.1, 0.2, 0.3]}]}
        )
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.Draft7Validator(_schema_for(name)).validate(
                {"name": "M", "elements": [{"type": "BALL", "co": [0, 0, 0], "stiffness": 100}]}
            )


def test_owned_object_cleans_allocated_data_without_reading_removed_object():
    from dcc_mcp_blender import _typed_data_ops as ops

    host = FakeHost()
    data = FakeData("Orphan")
    host.data.curves.data = data
    ops._owned_object_from_data(host, data, host.data.curves, "Orphan")
    assert host.data.objects == [] and host.data.curves == []

    for stem, collection_name in (
        ("create_curve", "curves"),
        ("create_text_data", "curves"),
        ("create_metaball", "metaballs"),
        ("create_volume", "volumes"),
    ):
        local_host = FakeHost()
        existing = FakeObject("Occupied", "CURVE", FakeData("Occupied"))
        local_host.data.objects.append(existing)
        allocated = FakeData("Occupied")
        collection = getattr(local_host.data, collection_name)
        collection.data = allocated
        ops._owned_object_from_data(local_host, allocated, collection, "Occupied")
        assert local_host.data.objects == [existing]
        assert collection == []


def test_owned_object_cleanup_never_orphan_purges_unrelated_data():
    from dcc_mcp_blender import _typed_data_ops as ops

    class PurgeTrackingHost(FakeHost):
        def __init__(self):
            super().__init__()
            self.purged = False
            self.data.orphans_purge = self._orphans_purge

        def _orphans_purge(self, **kwargs):
            self.purged = True
            raise AssertionError("orphans_purge must not touch unrelated scene data")

    host = PurgeTrackingHost()
    unrelated = FakeData("UnrelatedOrphan")
    unrelated.users = 0
    host.data.curves.append(unrelated)
    allocated = FakeData("Failed")
    allocated.users = 0
    host.data.curves.append(allocated)
    ops._owned_object(host, None, allocated, host.data.curves, "Failed")
    assert host.purged is False
    assert host.data.curves == [unrelated]

    # A same-named pre-existing data-block of a different identity must not be removed.
    other = FakeData("Failed")
    host.data.curves.append(other)
    ops._owned_object(host, None, FakeData("Failed"), host.data.curves, "Failed")
    assert host.data.curves == [unrelated, other]


def test_convert_typed_data_metaball_guard_checks_remaining_scene_state():
    from dcc_mcp_blender import _typed_data_ops as ops

    class MetaData(FakeData):
        pass

    class MeshData(FakeData):
        def __init__(self, name):
            super().__init__(name)
            self.vertices = []
            self.edges = []
            self.polygons = []

    class ConvertHost(FakeHost):
        def __init__(self):
            super().__init__()
            self.meta_removed = False
            self.data.orphans_purge = lambda **kwargs: None

        def convert(self, **kwargs):
            source = self.context.view_layer.objects.active
            assert source.type == "META"
            mesh = MeshData(source.data.name)
            replacement = FakeObject(f"{source.name}.001", "MESH", mesh)
            self.data.metaballs.remove(source.data)
            self.data.objects.remove(source, do_unlink=True)
            for item in list(self.context.selected_objects):
                if item is source:
                    item.select_set(False)
            self.data.objects.append(replacement)
            replacement._host = self
            replacement.select_set(True)
            self.context.view_layer.objects.active = replacement
            self.meta_removed = True
            return {"FINISHED"}

    host = ConvertHost()
    host.ops = SimpleNamespace(object=SimpleNamespace(convert=host.convert))
    meta = MetaData("Blob")
    host.data.metaballs.append(meta)
    obj = FakeObject("Blob", "META", meta)
    other = FakeObject("Anchor", "CURVE", FakeData("Anchor"))
    host.data.objects.extend([obj, other])
    for item in (obj, other):
        item._host = host
    obj.select_set(True)
    other.select_set(True)
    host.context.view_layer.objects.active = obj
    host.context.scene.frame_current = 7

    result = ops.convert_typed_data(host, {"name": "Blob", "target": "MESH"})
    assert result["success"] is True, result
    assert host.meta_removed is True
    assert host.context.scene.frame_current == 7
    assert host.context.view_layer.objects.active.name == "Blob"
    assert host.context.view_layer.objects.active.type == "MESH"
    assert sorted(item.name for item in host.context.selected_objects) == ["Anchor", "Blob"]
    assert bpy_names(host.data.objects) == {"Blob", "Anchor"}

    # Any unexpected change to other objects' selection, frame or mode must be caught.
    host2 = ConvertHost()
    host2.ops = SimpleNamespace(object=SimpleNamespace(convert=host2.convert))
    meta2 = MetaData("Blob")
    host2.data.metaballs.append(meta2)
    obj2 = FakeObject("Blob", "META", meta2)
    other2 = FakeObject("Anchor", "CURVE", FakeData("Anchor"))
    host2.data.objects.extend([obj2, other2])
    for item in (obj2, other2):
        item._host = host2
    obj2.select_set(True)
    other2.select_set(True)
    host2.context.view_layer.objects.active = obj2
    host2.context.scene.frame_current = 7
    original_capture = ops._capture_selection
    calls = []

    def first_capture_only(bpy_module, excluded=None):
        result = original_capture(bpy_module, excluded)
        calls.append((result, excluded))
        if len(calls) == 1:
            return ("Foreign",), None, result[2], result[3]
        return result

    ops._capture_selection = first_capture_only
    try:
        mismatch = ops.convert_typed_data(host2, {"name": "Blob", "target": "MESH"})
    finally:
        ops._capture_selection = original_capture
    assert mismatch["success"] is False
    assert mismatch["error"] == "selection_restore_failed"
    assert mismatch["context"]["committed"] is True
    assert mismatch["context"]["converted"] == "MESH"
    assert len(calls) == 2
    assert calls[0][1] == ("Blob",) and calls[1][1] == ("Blob",)
    assert other2 in host2.context.selected_objects


def test_convert_typed_data_guards_metaball_family_shared_data_and_post_commit_readback():
    from dcc_mcp_blender import _typed_data_ops as ops

    # 1. Multi-object metaball family rejected before conversion.
    host_family = FakeHost()
    b1 = FakeObject("My.Ball", "META", FakeData("M1"))
    b2 = FakeObject("My.Ball.001", "META", FakeData("M2"))
    other_meta = FakeObject("My.Other", "META", FakeData("M3"))
    host_family.data.objects.extend([b1, b2, other_meta])
    called = []
    host_family.ops = SimpleNamespace(object=SimpleNamespace(convert=lambda **kw: called.append(kw) or {"FINISHED"}))
    res = ops.convert_typed_data(host_family, {"name": "My.Ball", "target": "MESH"})
    assert res["success"] is False and res["error"] == "metaball_family_conflict"
    assert res["context"]["family_members"] == ["My.Ball", "My.Ball.001"]
    assert called == []

    # 2. Shared curve data-block rejected before conversion.
    host_shared = FakeHost()
    shared_curve = FakeData("SharedCurveData")
    shared_curve.users = 2
    c1 = FakeObject("CurveA", "CURVE", shared_curve)
    c2 = FakeObject("CurveB", "CURVE", shared_curve)
    host_shared.data.objects.extend([c1, c2])
    host_shared.ops = SimpleNamespace(object=SimpleNamespace(convert=lambda **kw: called.append(kw) or {"FINISHED"}))
    res_shared = ops.convert_typed_data(host_shared, {"name": "CurveA", "target": "MESH"})
    assert res_shared["success"] is False and res_shared["error"] == "shared_datablock"
    assert res_shared["context"]["shared_objects"] == ["CurveB"]
    assert called == []

    # 3. Post-commit metaball readback failure keeps the replacement mesh instead of deleting it.
    class MeshData(FakeData):
        def __init__(self, name):
            super().__init__(name)
            self.vertices = []
            self.edges = []
            self.polygons = []

    host_commit = FakeHost()
    meta = FakeData("SoloBlob")
    host_commit.data.metaballs.append(meta)
    solo = FakeObject("SoloBlob", "META", meta)
    solo._host = host_commit
    host_commit.data.objects.append(solo)

    def convert_solo(**kwargs):
        mesh = MeshData("SoloBlob")
        replacement = FakeObject("SoloBlob.001", "MESH", mesh)
        replacement._host = host_commit
        host_commit.data.metaballs.remove(meta)
        host_commit.data.objects.remove(solo)
        host_commit.data.objects.append(replacement)
        host_commit.context.view_layer.objects.active = replacement
        return {"FINISHED"}

    host_commit.ops = SimpleNamespace(object=SimpleNamespace(convert=convert_solo))
    original_summary = ops._object_summary

    def fail_summary(obj, bpy_mod):
        raise RuntimeError("summary readback boom")

    ops._object_summary = fail_summary
    try:
        res_commit = ops.convert_typed_data(host_commit, {"name": "SoloBlob", "target": "MESH"})
    finally:
        ops._object_summary = original_summary
    assert res_commit["success"] is False
    assert res_commit["context"]["committed"] is True
    assert res_commit["context"]["converted_name"] == "SoloBlob"
    assert bpy_names(host_commit.data.objects) == {"SoloBlob"}
    assert host_commit.data.objects.get("SoloBlob").type == "MESH"


def test_edit_curve_splines_rollback_restores_full_curve_state():
    from dcc_mcp_blender import _typed_data_ops as ops

    class FakeSplinePoint:
        def __init__(self, co=(0.0, 0.0, 0.0), weight=1.0, radius=1.0, tilt=0.0):
            self.co = tuple(co) + (1.0,) if len(co) == 3 else tuple(co)
            self.weight = weight
            self.radius = radius
            self.tilt = tilt
            self.weight_softbody = 1.0
            self.hide = False
            self.select = False

    class FakeSplinePoints(list):
        def add(self, count):
            self.extend(FakeSplinePoint() for _ in range(count))

    class FakeSpline:
        def __init__(self, kind):
            self.type = kind
            self.use_cyclic_u = False
            self.resolution_u = 12
            self.order_u = 4
            self.use_endpoint_u = False
            self.radius_interpolation = "LINEAR"
            self.tilt_interpolation = "LINEAR"
            self.use_smooth = False
            self.hide = False
            self.material_index = 0
            self.points = FakeSplinePoints([FakeSplinePoint()])
            self.bezier_points = FakeSplinePoints()

    class FakeSplines(list):
        cleared = 0

        def clear(self):
            self.cleared += 1
            list.clear(self)

        def new(self, kind):
            spline = FakeSpline(kind)
            self.append(spline)
            return spline

    class FakeCurveData(FakeData):
        def __init__(self, name):
            super().__init__(name)
            self.dimensions = "3D"
            self.fill_mode = "FULL"
            self.resolution_u = 12
            self.render_resolution_u = 12
            self.extrude = 0.0
            self.bevel_depth = 0.0
            self.bevel_resolution = 0
            self.bevel_mode = "ROUND"
            self.twist_mode = "MINIMUM"
            self.twist_smooth = 0.0
            self.bevel_object = None
            self.taper_object = None
            self.use_map_taper = False
            self.use_fill_caps = False
            self.splines = FakeSplines()

    host = FakeHost()
    bevel_orig = FakeObject("BevelOrig", "CURVE", FakeCurveData("BevelOrig"))
    taper_orig = FakeObject("TaperOrig", "CURVE", FakeCurveData("TaperOrig"))
    bevel_new = FakeObject("BevelNew", "CURVE", FakeCurveData("BevelNew"))
    taper_new = FakeObject("TaperNew", "CURVE", FakeCurveData("TaperNew"))
    curve_data = FakeCurveData("TargetCurve")
    curve_data.bevel_object = bevel_orig
    curve_data.taper_object = taper_orig
    spline = curve_data.splines.new("NURBS")
    spline.use_cyclic_u = False
    spline.resolution_u = 24
    spline.order_u = 3
    spline.use_endpoint_u = True
    spline.radius_interpolation = "CARDINAL"
    spline.tilt_interpolation = "BSPLINE"
    spline.use_smooth = True
    spline.hide = True
    spline.material_index = 2
    spline.points.add(2)
    for idx, pt in enumerate(spline.points):
        pt.co = (float(idx), 0.0, 0.0, 1.0)
        pt.weight = 1.0 + idx * 0.5
        pt.radius = 0.5 + idx * 0.25
        pt.tilt = 0.1 * idx
        pt.hide = idx == 1
        pt.select = idx == 2
        pt.weight_softbody = 0.25 + idx * 0.25
    target_obj = FakeObject("TargetCurve", "CURVE", curve_data)
    host.data.objects.extend([target_obj, bevel_orig, taper_orig, bevel_new, taper_new])
    before_summary = ops._curve_summary(curve_data)

    original_verify = ops._verify_spline
    original_assign = ops._assign_optional
    original_bpy = ops._bpy
    ops._bpy = lambda: host

    # Failure before data.splines.clear() must not clear or rebuild splines.
    def fail_assign(data, changes):
        data.resolution_u = 99
        raise RuntimeError("injected pre-clear failure")

    ops._assign_optional = fail_assign
    try:
        pre_result = ops.edit_curve_splines(
            host,
            {
                "name": "TargetCurve",
                "splines": [{"type": "POLY", "points": [[0, 0, 0], [5, 0, 0]]}],
                "resolution_u": 8,
            },
        )
    finally:
        ops._assign_optional = original_assign
        ops._bpy = original_bpy
    assert pre_result["success"] is False
    assert curve_data.splines.cleared == 0
    assert curve_data.splines[0] is spline
    assert curve_data.resolution_u == 12

    # Failure after data.splines.clear() restores full spline & extra writable state.
    ops._bpy = lambda: host

    def fail_verify(s, spec):
        raise RuntimeError("injected spline readback failure")

    ops._verify_spline = fail_verify
    try:
        result = ops.edit_curve_splines(
            host,
            {
                "name": "TargetCurve",
                "splines": [{"type": "POLY", "points": [[0, 0, 0], [5, 0, 0]]}],
                "bevel_object": "BevelNew",
                "taper_object": "TaperNew",
                "resolution_u": 8,
            },
        )
    finally:
        ops._verify_spline = original_verify
        ops._bpy = original_bpy

    assert result["success"] is False, result
    assert ops._curve_summary(curve_data) == before_summary
    assert curve_data.bevel_object is bevel_orig
    assert curve_data.taper_object is taper_orig
    restored_spline = curve_data.splines[0]
    assert restored_spline.resolution_u == 24
    assert restored_spline.order_u == 3
    assert restored_spline.use_endpoint_u is True
    assert restored_spline.radius_interpolation == "CARDINAL"
    assert restored_spline.tilt_interpolation == "BSPLINE"
    assert restored_spline.use_smooth is True
    assert restored_spline.hide is True
    assert restored_spline.material_index == 2
    assert restored_spline.points[1].hide is True
    assert restored_spline.points[2].select is True
    assert restored_spline.points[1].weight_softbody == pytest.approx(0.5)


def test_set_volume_properties_rollback_with_ephemeral_wrappers():
    from dcc_mcp_blender import _typed_data_ops as ops

    class Wrapper:
        def __init__(self, backing):
            object.__setattr__(self, "_backing", backing)

        def __getattr__(self, key):
            return self._backing[key]

        def __setattr__(self, key, value):
            self._backing[key] = value

    class EphemeralVolumeData(FakeData):
        def __init__(self, name):
            super().__init__(name)
            self.filepath = "//valid.vdb"
            self.is_sequence = False
            self.frame_start = 1
            self.frame_offset = 0
            self.frame_duration = 1
            self.sequence_mode = "CLIP"
            self._display = {
                "density": 1.0,
                "interpolation_method": "LINEAR",
                "slice_axis": "AUTO",
                "slice_depth": 0.5,
                "use_slice": False,
                "wireframe_type": "BOUNDS",
                "wireframe_detail": "COARSE",
            }
            self._render = {
                "step_size": 0.0,
                "precision": "HALF",
                "space": "OBJECT",
                "clipping": 0.001,
            }
            self.grids = SimpleNamespace(is_loaded=False, error_message="", __len__=lambda: 0)

        @property
        def display(self):
            return Wrapper(self._display)

        @property
        def render(self):
            return Wrapper(self._render)

    host = FakeHost()
    vol_data = EphemeralVolumeData("Cloud")
    vol_obj = FakeObject("Cloud", "VOLUME", vol_data)
    host.data.objects.append(vol_obj)
    original_verify = ops._verify_volume_changes

    def fail_verify(data, changes, unsupported):
        raise RuntimeError("injected volume readback failure")

    ops._verify_volume_changes = fail_verify
    try:
        result = ops.set_volume_properties(
            host,
            {"name": "Cloud", "display_density": 4.0, "render_step_size": 0.25, "frame_duration": 10},
        )
    finally:
        ops._verify_volume_changes = original_verify
    assert result["success"] is False
    assert vol_data._display["density"] == 1.0
    assert vol_data._render["step_size"] == 0.0
    assert vol_data.frame_duration == 1


def test_relink_volume_loads_grids_and_rolls_back_on_error():
    from dcc_mcp_blender import _typed_data_ops as ops

    class FakeGrids(list):
        def __init__(self, known_paths):
            super().__init__()
            self._known = known_paths
            self.is_loaded = True
            self.error_message = ""
            self.load_calls = []

        def attach(self, owner):
            self._owner = owner

        def load(self):
            path = self._owner.filepath
            self.load_calls.append(path)
            if path in self._known:
                self.is_loaded = True
                self.error_message = ""
                return True
            self.is_loaded = False
            self.error_message = f"{path} not found"
            return False

    class VolumeData(FakeData):
        def __init__(self, name, path, grids):
            super().__init__(name)
            self._filepath = path
            self.is_sequence = False
            self.frame_start = 1
            self.frame_offset = 0
            self.frame_duration = 1
            self.sequence_mode = "CLIP"
            self.display = SimpleNamespace(
                density=1.0,
                interpolation_method="LINEAR",
                slice_axis="AUTO",
                slice_depth=0.5,
                use_slice=False,
                wireframe_type="BOUNDS",
                wireframe_detail="COARSE",
            )
            self.render = SimpleNamespace(step_size=0.0, precision="HALF", space="OBJECT", clipping=0.001)
            self.grids = grids
            grids.attach(self)

        @property
        def filepath(self):
            return self._filepath

        @filepath.setter
        def filepath(self, value):
            self._filepath = value
            self.grids.is_loaded = False
            self.grids.error_message = ""

    host = FakeHost()
    grids = FakeGrids({"//good.vdb"})
    vol_data = VolumeData("Cloud", "//good.vdb", grids)
    host.data.objects.append(FakeObject("Cloud", "VOLUME", vol_data))

    bad = ops.relink_volume(host, {"name": "Cloud", "filepath": "//missing.vdb"})
    assert bad["success"] is False
    assert vol_data.filepath == "//good.vdb"
    assert vol_data.grids.is_loaded is True
    assert grids.load_calls == ["//missing.vdb", "//good.vdb"]


def bpy_names(collection):
    return {item.name for item in collection}
