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

    def __contains__(self, item):
        if isinstance(item, str):
            return self.get(item) is not None
        return super().__contains__(item)

    def new(self, name, **kwargs):
        raise AssertionError("unexpected allocation")

    def remove(self, item):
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
            view_layer=SimpleNamespace(active=None, objects=SimpleNamespace(active=None), update=lambda: None),
        )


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
