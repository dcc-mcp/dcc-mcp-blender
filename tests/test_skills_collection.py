"""Tests for blender-collection skill tool input schemas."""

from __future__ import annotations

import ast
from pathlib import Path

import yaml

SKILLS_DIR = Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_blender" / "skills" / "blender-collection"


class TestCollectionToolSchemas:
    """Ensure all blender-collection tools declare input_schema matching script signatures."""

    ALL_TOOLS = (
        "create_collection",
        "link_to_collection",
        "list_collections",
    )

    @staticmethod
    def _load_tools_by_name():
        tools_path = SKILLS_DIR / "tools.yaml"
        data = yaml.safe_load(tools_path.read_text(encoding="utf-8"))
        return {entry["name"]: entry for entry in data["tools"]}

    @staticmethod
    def _script_signature(tool_name: str):
        script_path = SKILLS_DIR / "scripts" / f"{tool_name}.py"
        tree = ast.parse(script_path.read_text(encoding="utf-8"), filename=str(script_path))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == tool_name:
                args = [arg.arg for arg in node.args.args]
                num_defaults = len(node.args.defaults)
                required = args[: len(args) - num_defaults] if num_defaults else list(args)
                return set(args), set(required)
        raise AssertionError(f"Function {tool_name} not found in {script_path}")

    def test_all_tools_declare_non_empty_input_schema(self):
        tools = self._load_tools_by_name()

        assert set(self.ALL_TOOLS) == set(tools.keys())
        for tool_name in self.ALL_TOOLS:
            schema = tools[tool_name].get("input_schema")
            assert isinstance(schema, dict) and schema, f"{tool_name} missing non-empty input_schema"
            assert schema["type"] == "object"
            assert schema["additionalProperties"] is False
            assert isinstance(schema.get("properties"), dict)

    def test_tools_match_script_signatures(self):
        tools = self._load_tools_by_name()

        for tool_name in self.ALL_TOOLS:
            schema = tools[tool_name]["input_schema"]
            expected_params, expected_required = self._script_signature(tool_name)
            schema_props = set(schema.get("properties", {}).keys())
            assert schema_props == expected_params, (
                f"{tool_name} input_schema.properties {schema_props} != script params {expected_params}"
            )

            schema_required = set(schema.get("required", []))
            assert schema_required == expected_required, (
                f"{tool_name} input_schema.required {schema_required} != script required {expected_required}"
            )

    def test_tool_schema_types_and_constraints(self):
        tools = self._load_tools_by_name()

        create_props = tools["create_collection"]["input_schema"]["properties"]
        assert create_props["name"]["type"] == "string"
        assert create_props["name"]["minLength"] == 1
        assert create_props["parent_collection"]["type"] == ["string", "null"]
        assert "minLength" not in create_props["parent_collection"]

        link_props = tools["link_to_collection"]["input_schema"]["properties"]
        assert link_props["object_name"]["type"] == "string"
        assert link_props["object_name"]["minLength"] == 1
        assert link_props["collection_name"]["type"] == "string"
        assert link_props["collection_name"]["minLength"] == 1

        list_schema = tools["list_collections"]["input_schema"]
        assert list_schema["properties"] == {}
        assert list_schema.get("required", []) == []
