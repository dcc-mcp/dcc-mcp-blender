"""Unit tests for blender-mesh skill scripts (bpy mocked)."""

from __future__ import annotations

from unittest.mock import MagicMock

from tests.conftest import load_and_call, make_mock_bpy


def _make_mesh_obj(name="Cube", vertex_count=8, edge_count=12, face_count=6):
    obj = MagicMock()
    obj.name = name
    obj.type = "MESH"
    obj.data = MagicMock()
    obj.data.name = name
    obj.data.vertices = [MagicMock()] * vertex_count
    obj.data.edges = [MagicMock()] * edge_count
    obj.data.polygons = [MagicMock()] * face_count
    obj.data.uv_layers = []
    obj.data.materials = []
    obj.modifiers = MagicMock()
    obj.modifiers.__iter__ = MagicMock(return_value=iter([]))
    return obj


class TestGetMeshInfo:
    def test_returns_counts(self):
        bpy = make_mock_bpy()
        obj = _make_mesh_obj("Cube", 8, 12, 6)
        bpy.data.objects.get.return_value = obj

        result = load_and_call("blender-mesh/scripts/get_mesh_info.py", bpy, object_name="Cube")
        assert result["success"] is True
        ctx = result["context"]
        assert ctx["vertex_count"] == 8
        assert ctx["edge_count"] == 12
        assert ctx["face_count"] == 6

    def test_not_found_returns_error(self):
        bpy = make_mock_bpy()
        bpy.data.objects.get.return_value = None
        result = load_and_call("blender-mesh/scripts/get_mesh_info.py", bpy, object_name="Ghost")
        assert result["success"] is False

    def test_non_mesh_returns_error(self):
        bpy = make_mock_bpy()
        obj = MagicMock()
        obj.type = "LIGHT"
        bpy.data.objects.get.return_value = obj
        result = load_and_call("blender-mesh/scripts/get_mesh_info.py", bpy, object_name="Sun")
        assert result["success"] is False


class TestAddModifier:
    def test_adds_subsurf(self):
        bpy = make_mock_bpy()
        obj = _make_mesh_obj()
        bpy.data.objects.get.return_value = obj
        bpy.context.view_layer.objects.active = None

        mod = MagicMock()
        mod.name = "Subdivision"
        mod.type = "SUBSURF"
        obj.modifiers.new = MagicMock(return_value=mod)

        result = load_and_call(
            "blender-mesh/scripts/add_modifier.py",
            bpy,
            object_name="Cube",
            modifier_type="SUBSURF",
        )
        assert result["success"] is True
        obj.modifiers.new.assert_called_once()

    def test_object_not_found(self):
        bpy = make_mock_bpy()
        bpy.data.objects.get.return_value = None
        result = load_and_call(
            "blender-mesh/scripts/add_modifier.py",
            bpy,
            object_name="Ghost",
            modifier_type="SUBSURF",
        )
        assert result["success"] is False

    def test_non_mesh_returns_error(self):
        bpy = make_mock_bpy()
        obj = MagicMock()
        obj.type = "LIGHT"
        bpy.data.objects.get.return_value = obj
        result = load_and_call(
            "blender-mesh/scripts/add_modifier.py",
            bpy,
            object_name="Sun",
            modifier_type="SUBSURF",
        )
        assert result["success"] is False

    def test_properties_applied(self):
        bpy = make_mock_bpy()
        obj = _make_mesh_obj()
        bpy.data.objects.get.return_value = obj

        mod = MagicMock()
        mod.name = "Subdivision"
        mod.type = "SUBSURF"
        mod.levels = 1
        obj.modifiers.new = MagicMock(return_value=mod)

        load_and_call(
            "blender-mesh/scripts/add_modifier.py",
            bpy,
            object_name="Cube",
            modifier_type="SUBSURF",
            properties={"levels": 3},
        )
        assert mod.levels == 3


class TestApplyModifier:
    def test_applies_modifier(self):
        bpy = make_mock_bpy()
        obj = _make_mesh_obj()
        mod = MagicMock()
        mod.name = "Subdivision"
        bpy.data.objects.get.return_value = obj
        obj.modifiers.get = MagicMock(return_value=mod)
        bpy.context.view_layer.objects.active = None

        result = load_and_call(
            "blender-mesh/scripts/apply_modifier.py",
            bpy,
            object_name="Cube",
            modifier_name="Subdivision",
        )
        assert result["success"] is True
        bpy.ops.object.modifier_apply.assert_called_once_with(modifier="Subdivision")

    def test_modifier_not_found(self):
        bpy = make_mock_bpy()
        obj = _make_mesh_obj()
        bpy.data.objects.get.return_value = obj
        obj.modifiers.get = MagicMock(return_value=None)

        result = load_and_call(
            "blender-mesh/scripts/apply_modifier.py",
            bpy,
            object_name="Cube",
            modifier_name="Ghost",
        )
        assert result["success"] is False


class TestListModifiers:
    def test_returns_modifier_list(self):
        bpy = make_mock_bpy()
        obj = _make_mesh_obj()
        mod1 = MagicMock()
        mod1.name = "Subdivision"
        mod1.type = "SUBSURF"
        mod1.show_viewport = True
        mod1.show_render = True

        obj.modifiers.__iter__ = MagicMock(return_value=iter([mod1]))
        bpy.data.objects.get.return_value = obj

        result = load_and_call("blender-mesh/scripts/list_modifiers.py", bpy, object_name="Cube")
        assert result["success"] is True
        assert result["context"]["count"] == 1
        assert result["context"]["modifiers"][0]["name"] == "Subdivision"

    def test_no_modifiers(self):
        bpy = make_mock_bpy()
        obj = _make_mesh_obj()
        obj.modifiers.__iter__ = MagicMock(return_value=iter([]))
        bpy.data.objects.get.return_value = obj

        result = load_and_call("blender-mesh/scripts/list_modifiers.py", bpy, object_name="Cube")
        assert result["success"] is True
        assert result["context"]["count"] == 0


class TestMeshToolSchemas:
    """Ensure all blender-mesh tools declare input_schema matching script signatures."""

    ALL_TOOLS = (
        "add_modifier",
        "apply_modifier",
        "list_modifiers",
        "get_mesh_info",
    )

    @staticmethod
    def _load_tools_by_name():
        from pathlib import Path

        import yaml

        tools_path = (
            Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_blender" / "skills" / "blender-mesh" / "tools.yaml"
        )
        data = yaml.safe_load(tools_path.read_text(encoding="utf-8"))
        return {entry["name"]: entry for entry in data["tools"]}

    @staticmethod
    def _script_signature(tool_name: str):
        import ast
        from pathlib import Path

        script_path = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "dcc_mcp_blender"
            / "skills"
            / "blender-mesh"
            / "scripts"
            / f"{tool_name}.py"
        )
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

        add_props = tools["add_modifier"]["input_schema"]["properties"]
        assert add_props["object_name"]["type"] == "string"
        assert add_props["object_name"]["minLength"] == 1
        assert add_props["modifier_type"]["type"] == "string"
        assert add_props["modifier_type"]["minLength"] == 1
        assert add_props["name"]["type"] == ["string", "null"]
        assert "minLength" not in add_props["name"]
        assert add_props["properties"]["type"] == ["object", "null"]

        apply_props = tools["apply_modifier"]["input_schema"]["properties"]
        assert apply_props["object_name"]["type"] == "string"
        assert apply_props["object_name"]["minLength"] == 1
        assert apply_props["modifier_name"]["type"] == "string"
        assert apply_props["modifier_name"]["minLength"] == 1

        list_props = tools["list_modifiers"]["input_schema"]["properties"]
        assert list_props["object_name"]["type"] == "string"
        assert list_props["object_name"]["minLength"] == 1

        info_props = tools["get_mesh_info"]["input_schema"]["properties"]
        assert info_props["object_name"]["type"] == "string"
        assert info_props["object_name"]["minLength"] == 1
