"""Unit tests for blender-materials skill scripts (bpy mocked)."""

from __future__ import annotations

from unittest.mock import MagicMock

from tests.conftest import load_and_call, make_mock_bpy


def _make_material(name="Material", use_nodes=True):
    mat = MagicMock()
    mat.name = name
    mat.use_nodes = use_nodes
    mat.users = 1
    # Mock Principled BSDF node
    bsdf = MagicMock()
    bsdf.inputs = {
        "Base Color": MagicMock(default_value=[1.0, 1.0, 1.0, 1.0]),
        "Metallic": MagicMock(default_value=0.0),
        "Roughness": MagicMock(default_value=0.5),
    }
    mat.node_tree.nodes.get = MagicMock(return_value=bsdf)
    return mat


class TestCreateMaterial:
    def test_creates_material(self):
        bpy = make_mock_bpy()
        mat = _make_material("RedMat")
        bpy.data.materials.new.return_value = mat

        result = load_and_call("blender-materials/scripts/create_material.py", bpy, name="RedMat")
        assert result["success"] is True
        bpy.data.materials.new.assert_called_once_with(name="RedMat")

    def test_sets_color_when_provided(self):
        bpy = make_mock_bpy()
        mat = _make_material("GreenMat")
        bpy.data.materials.new.return_value = mat

        result = load_and_call(
            "blender-materials/scripts/create_material.py",
            bpy,
            name="GreenMat",
            color=[0.0, 1.0, 0.0],
        )
        assert result["success"] is True

    def test_metallic_roughness_applied(self):
        bpy = make_mock_bpy()
        mat = _make_material()
        bpy.data.materials.new.return_value = mat

        result = load_and_call(
            "blender-materials/scripts/create_material.py",
            bpy,
            name="MetalMat",
            metallic=1.0,
            roughness=0.1,
        )
        assert result["success"] is True


class TestAssignMaterial:
    def test_assigns_to_mesh(self):
        bpy = make_mock_bpy()
        mat = _make_material("MyMat")
        obj = MagicMock()
        obj.name = "Cube"
        obj.type = "MESH"
        obj.material_slots = [MagicMock()]

        bpy.data.objects.get.return_value = obj
        bpy.data.materials.get.return_value = mat

        result = load_and_call(
            "blender-materials/scripts/assign_material.py",
            bpy,
            object_name="Cube",
            material_name="MyMat",
        )
        assert result["success"] is True

    def test_object_not_found(self):
        bpy = make_mock_bpy()
        bpy.data.objects.get.return_value = None
        bpy.data.materials.get.return_value = MagicMock()

        result = load_and_call(
            "blender-materials/scripts/assign_material.py",
            bpy,
            object_name="Ghost",
            material_name="Mat",
        )
        assert result["success"] is False

    def test_material_not_found(self):
        bpy = make_mock_bpy()
        obj = MagicMock()
        obj.type = "MESH"
        bpy.data.objects.get.return_value = obj
        bpy.data.materials.get.return_value = None

        result = load_and_call(
            "blender-materials/scripts/assign_material.py",
            bpy,
            object_name="Cube",
            material_name="GhostMat",
        )
        assert result["success"] is False

    def test_non_mesh_returns_error(self):
        bpy = make_mock_bpy()
        obj = MagicMock()
        obj.name = "Camera"
        obj.type = "CAMERA"
        bpy.data.objects.get.return_value = obj
        bpy.data.materials.get.return_value = MagicMock()

        result = load_and_call(
            "blender-materials/scripts/assign_material.py",
            bpy,
            object_name="Camera",
            material_name="Mat",
        )
        assert result["success"] is False


class TestSetMaterialColor:
    def test_sets_rgb_color(self):
        bpy = make_mock_bpy()
        mat = _make_material("ColorMat")
        bpy.data.materials.get.return_value = mat

        result = load_and_call(
            "blender-materials/scripts/set_material_color.py",
            bpy,
            material_name="ColorMat",
            color=[1.0, 0.0, 0.0],
        )
        assert result["success"] is True

    def test_material_not_found(self):
        bpy = make_mock_bpy()
        bpy.data.materials.get.return_value = None

        result = load_and_call(
            "blender-materials/scripts/set_material_color.py",
            bpy,
            material_name="Ghost",
            color=[1.0, 0.0, 0.0],
        )
        assert result["success"] is False

    def test_no_nodes_returns_error(self):
        bpy = make_mock_bpy()
        mat = _make_material(use_nodes=False)
        bpy.data.materials.get.return_value = mat

        result = load_and_call(
            "blender-materials/scripts/set_material_color.py",
            bpy,
            material_name="NoNodeMat",
            color=[1.0, 0.0, 0.0],
        )
        assert result["success"] is False


class TestListMaterials:
    def test_empty_returns_zero(self):
        bpy = make_mock_bpy(data_attrs={"materials": []})
        result = load_and_call("blender-materials/scripts/list_materials.py", bpy)
        assert result["success"] is True
        assert result["context"]["count"] == 0

    def test_lists_all_materials(self):
        mat1 = _make_material("Mat1")
        mat2 = _make_material("Mat2")
        bpy = make_mock_bpy(data_attrs={"materials": [mat1, mat2]})
        result = load_and_call("blender-materials/scripts/list_materials.py", bpy)
        assert result["success"] is True
        assert result["context"]["count"] == 2


class TestDeleteMaterial:
    def test_deletes_existing(self):
        bpy = make_mock_bpy()
        mat = _make_material("ToDelete")
        bpy.data.materials.get.return_value = mat

        result = load_and_call("blender-materials/scripts/delete_material.py", bpy, name="ToDelete")
        assert result["success"] is True
        bpy.data.materials.remove.assert_called_once_with(mat)

    def test_delete_nonexistent_returns_error(self):
        bpy = make_mock_bpy()
        bpy.data.materials.get.return_value = None

        result = load_and_call("blender-materials/scripts/delete_material.py", bpy, name="Ghost")
        assert result["success"] is False


class TestMaterialToolSchemas:
    """Ensure all blender-materials tools declare input_schema matching script signatures."""

    ALL_TOOLS = (
        "create_material",
        "assign_material",
        "set_material_color",
        "list_materials",
        "delete_material",
        "export_materialx",
        "import_materialx",
        "inspect_face_materials",
        "assign_face_materials",
    )

    CORE_TOOLS = (
        "create_material",
        "assign_material",
        "set_material_color",
        "delete_material",
    )

    @staticmethod
    def _load_tools_by_name():
        from pathlib import Path

        import yaml

        tools_path = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "dcc_mcp_blender"
            / "skills"
            / "blender-materials"
            / "tools.yaml"
        )
        data = yaml.safe_load(tools_path.read_text(encoding="utf-8"))
        return {entry["name"]: entry for entry in data["tools"]}

    @staticmethod
    def _script_signature(tool_name: str):
        import ast
        from pathlib import Path

        if tool_name == "assign_material":
            script_path = Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_blender" / "_modeling_scene.py"
        else:
            script_path = (
                Path(__file__).resolve().parents[1]
                / "src"
                / "dcc_mcp_blender"
                / "skills"
                / "blender-materials"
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

    def test_core_tools_match_script_signatures(self):
        tools = self._load_tools_by_name()

        for tool_name in self.CORE_TOOLS:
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

    def test_core_tool_schema_types_and_defaults(self):
        tools = self._load_tools_by_name()

        create_props = tools["create_material"]["input_schema"]["properties"]
        assert create_props["name"]["type"] == "string"
        assert create_props["name"]["minLength"] == 1
        assert create_props["color"] == {
            "type": "array",
            "minItems": 3,
            "maxItems": 4,
            "items": {"type": "number"},
            "description": "Optional [R, G, B] or [R, G, B, A] base color (0.0 to 1.0). Defaults to white.",
        }
        assert create_props["metallic"]["type"] == "number"
        assert create_props["metallic"]["default"] == 0.0
        assert create_props["roughness"]["type"] == "number"
        assert create_props["roughness"]["default"] == 0.5
        assert create_props["use_nodes"]["type"] == "boolean"
        assert create_props["use_nodes"]["default"] is True

        assign_props = tools["assign_material"]["input_schema"]["properties"]
        assert assign_props["object_name"]["type"] == "string"
        assert assign_props["object_name"]["minLength"] == 1
        assert assign_props["material_name"]["type"] == "string"
        assert assign_props["material_name"]["minLength"] == 1
        assert assign_props["slot_index"]["type"] == "integer"
        assert assign_props["slot_index"]["minimum"] == 0
        assert assign_props["slot_index"]["maximum"] == 63
        assert assign_props["slot_index"]["default"] == 0

        color_props = tools["set_material_color"]["input_schema"]["properties"]
        assert color_props["material_name"]["type"] == "string"
        assert color_props["material_name"]["minLength"] == 1
        assert color_props["color"]["type"] == "array"
        assert color_props["color"]["minItems"] == 3
        assert color_props["color"]["maxItems"] == 4
        assert color_props["color"]["items"] == {"type": "number"}

        delete_props = tools["delete_material"]["input_schema"]["properties"]
        assert delete_props["name"]["type"] == "string"
        assert delete_props["name"]["minLength"] == 1
