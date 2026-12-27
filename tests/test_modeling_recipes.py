"""Pure-Python contract tests for the bundled Blender modeling recipe pack."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple
from unittest.mock import MagicMock

import pytest
from dcc_mcp_core import scan_and_load_strict, yaml_loads
from dcc_mcp_core.recipes import load_recipe_pack, register_recipes_tools, validate_recipe_inputs
from jsonschema import Draft202012Validator, ValidationError

SKILL_DIR = Path(__file__).parents[1] / "src" / "dcc_mcp_blender" / "skills" / "blender-mesh-ops"
TOOLS_PATH = SKILL_DIR / "tools.yaml"
RECIPES_PATH = SKILL_DIR / "references" / "RECIPES.yaml"

SAMPLE_DIGEST = "a" * 64

EXPECTED_RECIPES: Set[str] = {
    "create_primitive",
    "loft_sections",
    "lathe_profile",
    "bevel_edges",
    "extrude_faces",
    "inset",
    "add_edge_loop",
    "boolean_op",
    "array_instances",
    "mirror",
    "set_pivot",
    "auto_uv",
    "uv_project",
    "assign_material",
    "merge_vertices",
    "triangulate_mesh",
    "cleanup_mesh",
    "combine_meshes",
    "get_poly_count",
}

BLENDER_TO_CANONICAL_UV_KEYS: Dict[str, str] = {
    "active_uv_map": "uv_set",
    "uv_coordinate_count": "uv_count",
}

VALID_INPUTS: Dict[str, Dict[str, Any]] = {
    "create_primitive": {"primitive_type": "cube", "name": "Body"},
    "loft_sections": {"sections": ["SectionA", "SectionB"]},
    "lathe_profile": {"profile": "ProfileCurve"},
    "bevel_edges": {"object_name": "Body", "edge_indices": [0, 1], "width": 0.05},
    "extrude_faces": {"object_name": "Body", "face_indices": [0]},
    "inset": {"object_name": "Body", "face_indices": [0], "thickness": 0.05},
    "add_edge_loop": {"object_name": "Body", "edge_indices": [0]},
    "boolean_op": {"input_a": "Body", "input_b": "Cutter", "operation": "subtract"},
    "array_instances": {"object_name": "Body", "count": 4, "offset": [2.0, 0.0, 0.0]},
    "mirror": {"object_name": "Body"},
    "set_pivot": {"object_name": "Body", "position": [0.0, 0.0, 0.0]},
    "auto_uv": {"object_name": "Body"},
    "uv_project": {"object_name": "Body", "projection": "planar", "axis": "y"},
    "assign_material": {"object_name": "Body", "material_name": "Steel"},
    "merge_vertices": {"object_name": "Body"},
    "triangulate_mesh": {"object_name": "Body"},
    "cleanup_mesh": {"object_name": "Body"},
    "combine_meshes": {"object_names": ["PartA", "PartB"]},
    "get_poly_count": {"object_name": "Body"},
}

INVALID_CASES: List[Tuple[str, Dict[str, Any], str]] = [
    ("create_primitive", {"primitive_type": "pyramid", "name": "Body"}, "not one of the allowed options"),
    ("create_primitive", {"primitive_type": "cube", "name": "Body", "size": 0}, "exclusive minimum"),
    ("create_primitive", {"primitive_type": "cube"}, "Missing required input: name"),
    ("loft_sections", {"sections": ["OnlyOne"]}, "fewer than the minimum"),
    ("loft_sections", {"sections": ["A", "A"]}, "unique"),
    ("lathe_profile", {"profile": "ProfileCurve", "segments": 2}, "below the minimum"),
    ("lathe_profile", {"profile": "ProfileCurve", "axis": "w"}, "not one of the allowed options"),
    ("bevel_edges", {"object_name": "Body", "edge_indices": [0], "width": 0}, "exclusive minimum"),
    ("bevel_edges", {"object_name": "Body", "width": 0.1}, "Missing required input: edge_indices"),
    ("extrude_faces", {"object_name": "Body"}, "Missing required input: face_indices"),
    ("extrude_faces", {"object_name": "Body", "face_indices": [0, 0]}, "unique"),
    ("inset", {"object_name": "Body", "face_indices": [0]}, "Missing required input: thickness"),
    ("add_edge_loop", {"object_name": "Body", "edge_indices": [0], "cuts": 0}, "below the minimum"),
    ("boolean_op", {"input_a": "A", "input_b": "B", "operation": "xor"}, "not one of the allowed options"),
    ("array_instances", {"object_name": "Body", "count": 1, "offset": [1.0, 0.0, 0.0]}, "below the minimum"),
    ("array_instances", {"object_name": "Body", "count": 4}, "Missing required input: offset"),
    ("mirror", {"object_name": "Body", "axis": "w"}, "not one of the allowed options"),
    ("set_pivot", {"object_name": "Body", "position": [0.0, 0.0]}, "fewer than the minimum"),
    ("auto_uv", {"object_name": "Body", "margin": 0.5}, "exceeds the maximum"),
    ("uv_project", {"object_name": "Body", "projection": "cube", "axis": "x"}, "does not match the required constant"),
    (
        "uv_project",
        {"object_name": "Body", "projection": "cylindrical", "axis": "y"},
        "does not match the required constant",
    ),
    ("assign_material", {"object_name": "Body"}, "Missing required input: material_name"),
    ("assign_material", {"object_name": "Body", "material_name": "Steel", "slot_index": -1}, "below the minimum"),
    ("merge_vertices", {"object_name": "Body", "threshold": -0.01}, "below the minimum"),
    ("cleanup_mesh", {"object_name": "Body", "extra_flag": True}, "Additional properties are not allowed"),
    ("combine_meshes", {"object_names": ["OnlyOne"]}, "fewer than the minimum"),
    ("triangulate_mesh", {"input_path": "/obj/geo1/box1"}, "Missing required input: object_name"),
    ("get_poly_count", {"object_name": ""}, "shorter than the minimum length"),
]


def _published_tools() -> Dict[str, Dict[str, Any]]:
    manifest = yaml_loads(TOOLS_PATH.read_text(encoding="utf-8"))
    return {"blender_mesh_ops__{}".format(tool["name"]): tool for tool in manifest.get("tools", [])}


def _recipe_handlers() -> Dict[str, Any]:
    loaded, skipped = scan_and_load_strict(extra_paths=[str(SKILL_DIR.parent)], dcc_name="blender")
    assert skipped == []

    server = MagicMock()
    handlers: Dict[str, Any] = {}
    server.register_handler.side_effect = lambda name, handler: handlers.__setitem__(name, handler)
    register_recipes_tools(server, skills=loaded, dcc_name="blender")
    return handlers


def _materialize_arguments(
    arguments: Dict[str, Any],
    inputs: Dict[str, Any],
    inputs_schema: Dict[str, Any],
) -> Dict[str, Any]:
    properties = inputs_schema.get("properties", {})
    materialized: Dict[str, Any] = {}
    for name, value in arguments.items():
        if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
            param = value[2:-1]
            materialized[name] = inputs[param] if param in inputs else properties[param]["default"]
        else:
            materialized[name] = value
    return materialized


def _mesh_state() -> Dict[str, Any]:
    return {
        "vertex_count": 8,
        "edge_count": 12,
        "face_count": 6,
        "mesh_digest": SAMPLE_DIGEST,
    }


def _mesh_counts(object_name: str = "Body") -> Dict[str, Any]:
    return {
        "object_name": object_name,
        "mesh_name": "{}Mesh".format(object_name),
        "vertex_count": 8,
        "edge_count": 12,
        "face_count": 6,
        "loop_count": 24,
        "material_count": 1,
        "uv_map_count": 1,
    }


def _sample_receipt(recipe_name: str) -> Dict[str, Any]:
    if recipe_name == "create_primitive":
        return {
            "parameters": {
                "primitive_type": "cube",
                "name": "Body",
                "location": [0.0, 0.0, 0.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "size": 1.0,
            },
            "readback": {
                "verified": True,
                "name": "Body",
                "type": "MESH",
                "location": [0.0, 0.0, 0.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "vertex_count": 8,
                "edge_count": 12,
                "face_count": 6,
            },
        }
    if recipe_name == "loft_sections":
        return {
            "parameters": {"output_name": "Loft", "sections": ["SectionA", "SectionB"]},
            "readback": {
                "verified": True,
                "object_name": "Loft",
                "source_objects": ["SectionA", "SectionB"],
                "vertex_count": 16,
                "edge_count": 24,
                "face_count": 8,
            },
        }
    if recipe_name == "lathe_profile":
        return {
            "parameters": {
                "axis": "y",
                "origin": [0.0, 0.0, 0.0],
                "output_name": "ProfileCurve_Lathe",
                "profile": "ProfileCurve",
                "segments": 32,
            },
            "readback": {
                "verified": True,
                "object_name": "ProfileCurve_Lathe",
                "vertex_count": 64,
                "edge_count": 96,
                "face_count": 32,
            },
        }
    if recipe_name == "bevel_edges":
        return {
            "object_name": "Body",
            "parameters": {"edge_indices": [0, 1], "segments": 1, "width": 0.05},
            "readback": {"verified": True, "before": _mesh_state(), "after": _mesh_state()},
        }
    if recipe_name == "extrude_faces":
        return {
            "object_name": "Body",
            "parameters": {"direction": [0.0, 0.0, 1.0], "distance": 0.0, "face_indices": [0]},
            "readback": {"verified": True, "before": _mesh_state(), "after": _mesh_state()},
        }
    if recipe_name == "inset":
        return {
            "object_name": "Body",
            "parameters": {"depth": 0.0, "face_indices": [0], "thickness": 0.05},
            "readback": {"verified": True, "before": _mesh_state(), "after": _mesh_state()},
        }
    if recipe_name == "add_edge_loop":
        return {
            "object_name": "Body",
            "parameters": {"cuts": 1, "edge_indices": [0]},
            "readback": {"verified": True, "before": _mesh_state(), "after": _mesh_state()},
        }
    if recipe_name == "boolean_op":
        return {
            "inputs": ["Body", "Cutter"],
            "parameters": {"apply": True, "operation": "subtract", "output_name": None},
            "readback": {
                "verified": True,
                "applied": True,
                "modifier_present": False,
                "object_name": "Body",
                "operand": "Cutter",
                "operation": "subtract",
                "mesh_before": _mesh_state(),
                "mesh_after": _mesh_state(),
            },
        }
    if recipe_name == "array_instances":
        return {
            "object_name": "Body",
            "parameters": {"apply": False, "count": 4, "offset": [2.0, 0.0, 0.0]},
            "readback": {
                "verified": True,
                "applied": False,
                "constant_offset": [2.0, 0.0, 0.0],
                "count": 4,
                "modifier_name": "Array_Instances",
                "modifier_type": "ARRAY",
                "mesh_before": _mesh_state(),
                "mesh_after": _mesh_state(),
            },
        }
    if recipe_name == "mirror":
        return {
            "object_name": "Body",
            "parameters": {"apply": False, "axis": "x", "bisect": False, "merge": True},
            "readback": {
                "verified": True,
                "applied": False,
                "axis": "x",
                "bisect": False,
                "merge": True,
                "modifier_name": "Mirror_X",
                "modifier_type": "MIRROR",
                "use_axis": [True, False, False],
                "mesh_before": _mesh_state(),
                "mesh_after": _mesh_state(),
            },
        }
    if recipe_name == "set_pivot":
        return {
            "object_name": "Body",
            "parameters": {"position": [0.0, 0.0, 0.0]},
            "readback": {"verified": True, "position": [0.0, 0.0, 0.0]},
        }
    if recipe_name == "auto_uv":
        return {
            "object_name": "Body",
            "parameters": {"margin": 0.001, "projection": "smart"},
            "readback": {
                "verified": True,
                "active_uv_map": "UVMap",
                "uv_map_count": 1,
                "uv_coordinate_count": 24,
                "uv_digest": SAMPLE_DIGEST,
            },
        }
    if recipe_name == "uv_project":
        return {
            "object_name": "Body",
            "parameters": {"axis": "y", "margin": 0.0, "projection": "planar"},
            "readback": {
                "verified": True,
                "active_uv_map": "UVMap",
                "uv_map_count": 1,
                "uv_coordinate_count": 24,
                "uv_digest": SAMPLE_DIGEST,
            },
        }
    if recipe_name == "assign_material":
        return {
            "parameters": {"material_name": "Steel", "object_name": "Body", "slot_index": 0},
            "readback": {"verified": True, "material_name": "Steel", "object_name": "Body", "slot_index": 0},
        }
    if recipe_name == "merge_vertices":
        return {
            "object_name": "Body",
            "threshold": 0.0001,
            "before": _mesh_counts(),
            "after": _mesh_counts(),
        }
    if recipe_name == "triangulate_mesh":
        return {
            "object_name": "Body",
            "before": _mesh_counts(),
            "after": _mesh_counts(),
        }
    if recipe_name == "cleanup_mesh":
        return {
            "object_name": "Body",
            "operations": ["remove_doubles", "fix_normals", "delete_loose"],
            "before": _mesh_counts(),
            "after": _mesh_counts(),
        }
    if recipe_name == "combine_meshes":
        receipt = _mesh_counts("PartA")
        receipt["source_objects"] = ["PartA", "PartB"]
        receipt["combined_count"] = 2
        return receipt
    return dict(_mesh_counts(), triangle_count=12)


def _project_uv_receipt_to_canonical(receipt: Dict[str, Any]) -> Dict[str, Any]:
    readback = receipt["readback"]
    projected: Dict[str, Any] = {
        "object_name": receipt["object_name"],
        "uv_digest": readback["uv_digest"],
        "changed": readback["verified"],
    }
    for blender_key, canonical_key in BLENDER_TO_CANONICAL_UV_KEYS.items():
        projected[canonical_key] = readback[blender_key]
    return projected


def test_recipe_pack_loads_with_expected_metadata() -> None:
    pack = load_recipe_pack(str(RECIPES_PATH), skill_name="blender-mesh-ops")
    assert {item.name for item in pack} == EXPECTED_RECIPES
    for item in pack:
        assert item.dcc == "blender"
        assert item.toolset_profiles == ["mesh-ops"]
        assert item.steps


def test_all_routed_tools_are_published_in_blender_mesh_ops_and_schemas_match() -> None:
    published = _published_tools()
    pack = load_recipe_pack(str(RECIPES_PATH), skill_name="blender-mesh-ops")

    routed: Set[str] = set()
    for recipe in pack:
        Draft202012Validator.check_schema(recipe.inputs_schema)
        Draft202012Validator.check_schema(recipe.output_contract)

        required_inputs = set(recipe.inputs_schema.get("required", []))
        properties = recipe.inputs_schema.get("properties", {})

        for step in recipe.steps or []:
            tool_name = step["tool"]
            routed.add(tool_name)
            assert tool_name in published, "Routed tool not published in blender-mesh-ops: {}".format(tool_name)

            tool_contract = published[tool_name]
            for value in (step.get("arguments") or {}).values():
                if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                    param = value[2:-1]
                    assert param in properties, "Unregistered placeholder ${{{}}} in {}".format(param, recipe.name)
                    assert param in required_inputs or "default" in properties[param], (
                        "Placeholder ${{{}}} in {} is neither required nor defaulted".format(param, recipe.name)
                    )

            materialized = _materialize_arguments(
                step.get("arguments") or {},
                VALID_INPUTS[recipe.name],
                recipe.inputs_schema,
            )
            Draft202012Validator(tool_contract["input_schema"]).validate(materialized)

        receipt = _sample_receipt(recipe.name)
        Draft202012Validator(recipe.output_contract).validate(receipt)
        if len(recipe.steps or []) == 1:
            final_tool = published[recipe.steps[0]["tool"]]
            if "output_schema" in final_tool:
                envelope = {"success": True, "message": "ok", "context": receipt}
                Draft202012Validator(final_tool["output_schema"]).validate(envelope)

    assert routed <= set(published)


def test_recipes_are_discoverable_and_applicable_through_core_handlers() -> None:
    handlers = _recipe_handlers()

    listed = handlers["recipes__list"](json.dumps({"skill": "blender-mesh-ops"}))
    assert listed["success"] is True
    assert {recipe["name"] for recipe in listed["context"]["recipes"]} == EXPECTED_RECIPES

    search = handlers["recipes__search"](json.dumps({"query": "loft", "dcc": "blender"}))
    assert search["success"] is True
    assert [recipe["name"] for recipe in search["context"]["recipes"]] == ["loft_sections"]

    fetched = handlers["recipes__get"](json.dumps({"skill": "blender-mesh-ops", "anchor": "auto_uv"}))
    assert fetched["success"] is True
    assert fetched["context"]["recipe"]["name"] == "auto_uv"

    for recipe_name, payload in VALID_INPUTS.items():
        validated = handlers["recipes__validate"](
            json.dumps({"skill": "blender-mesh-ops", "recipe": recipe_name, "inputs": payload})
        )
        assert validated["success"] is True, recipe_name
        assert validated["context"]["valid"] is True, (recipe_name, validated["context"]["errors"])

        applied = handlers["recipes__apply"](
            json.dumps({"skill": "blender-mesh-ops", "recipe": recipe_name, "inputs": payload})
        )
        assert applied["success"] is True, recipe_name
        assert applied["context"]["inputs"] == payload
        assert applied["context"]["steps"]


@pytest.mark.parametrize(("recipe_name", "payload", "expected_fragment"), INVALID_CASES)
def test_invalid_inputs_are_rejected(recipe_name: str, payload: Dict[str, Any], expected_fragment: str) -> None:
    handlers = _recipe_handlers()
    pack = {item.name: item.to_dict() for item in load_recipe_pack(str(RECIPES_PATH), skill_name="blender-mesh-ops")}

    direct_errors = validate_recipe_inputs(pack[recipe_name], payload)
    assert direct_errors, "Expected validation errors for {}: {}".format(recipe_name, payload)
    assert any(expected_fragment in error for error in direct_errors), direct_errors

    applied = handlers["recipes__apply"](
        json.dumps({"skill": "blender-mesh-ops", "recipe": recipe_name, "inputs": payload})
    )
    assert applied["success"] is False
    assert applied["message"] == "Recipe inputs are invalid."


def test_invalid_input_values_are_not_echoed() -> None:
    handlers = _recipe_handlers()
    sentinel = "do-not-echo-this-value"

    invalid = handlers["recipes__apply"](
        json.dumps(
            {
                "skill": "blender-mesh-ops",
                "recipe": "array_instances",
                "inputs": {"object_name": "Body", "count": sentinel, "offset": [1.0, 0.0, 0.0]},
            }
        )
    )
    assert invalid["success"] is False
    assert sentinel not in json.dumps(invalid)


@pytest.mark.parametrize("recipe_name", ["auto_uv", "uv_project"])
def test_uv_output_contract_uses_blender_keys_and_rejects_empty_readback(recipe_name: str) -> None:
    pack = {item.name: item for item in load_recipe_pack(str(RECIPES_PATH), skill_name="blender-mesh-ops")}
    validator = Draft202012Validator(pack[recipe_name].output_contract)
    valid = _sample_receipt(recipe_name)
    validator.validate(valid)

    # Confirm native Blender UV keys project cleanly to canonical mesh-ops keys.
    projected = _project_uv_receipt_to_canonical(valid)
    assert projected["uv_set"] == valid["readback"]["active_uv_map"]
    assert projected["uv_count"] == valid["readback"]["uv_coordinate_count"]
    assert projected["uv_count"] >= 1
    assert projected["changed"] is True

    # Native contract must reject missing/empty/unverified Blender UV evidence.
    missing_active = dict(valid, readback={k: v for k, v in valid["readback"].items() if k != "active_uv_map"})
    with pytest.raises(ValidationError):
        validator.validate(missing_active)

    zero_maps = dict(valid, readback=dict(valid["readback"], uv_map_count=0))
    with pytest.raises(ValidationError):
        validator.validate(zero_maps)

    zero_coords = dict(valid, readback=dict(valid["readback"], uv_coordinate_count=0))
    with pytest.raises(ValidationError):
        validator.validate(zero_coords)

    bad_digest = dict(valid, readback=dict(valid["readback"], uv_digest="not-a-digest"))
    with pytest.raises(ValidationError):
        validator.validate(bad_digest)

    unverified = dict(valid, readback=dict(valid["readback"], verified=False))
    with pytest.raises(ValidationError):
        validator.validate(unverified)

    # Core's canonical key names alone must not satisfy Blender's native contract.
    canonical_only_readback = {
        "verified": True,
        "uv_set": "UVMap",
        "uv_count": 24,
        "uv_digest": SAMPLE_DIGEST,
    }
    with pytest.raises(ValidationError):
        validator.validate(dict(valid, readback=canonical_only_readback))
