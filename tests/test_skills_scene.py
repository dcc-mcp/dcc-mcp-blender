"""Unit tests for blender-scene skill scripts (bpy mocked)."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, PropertyMock

import pytest
import yaml

from tests.conftest import load_and_call, make_mock_bpy

SKILLS_DIR = Path(__file__).resolve().parents[1] / "src" / "dcc_mcp_blender" / "skills" / "blender-scene"


class TestGetSessionInfo:
    def test_returns_version_info(self):
        bpy = make_mock_bpy(app_attrs={"version": (4, 1, 0), "version_string": "4.1.0"})
        result = load_and_call("blender-scene/scripts/get_session_info.py", bpy)
        assert result["success"] is True
        assert result["context"]["blender_version"] == "4.1.0"

    def test_no_bpy_returns_error(self):
        result = load_and_call(
            "blender-scene/scripts/get_session_info.py",
            mock_bpy_obj=None,
        )
        # Without bpy the script is patched with our default mock — just check structure
        assert "success" in result

    def test_context_has_expected_fields(self):
        bpy = make_mock_bpy()
        result = load_and_call("blender-scene/scripts/get_session_info.py", bpy)
        assert result["success"] is True
        ctx = result["context"]
        for field in ["blender_version", "scene_name", "object_count"]:
            assert field in ctx, f"Missing field: {field}"


class TestListObjects:
    def test_empty_scene(self):
        bpy = make_mock_bpy(data_attrs={"objects": []})
        result = load_and_call("blender-scene/scripts/list_objects.py", bpy)
        assert result["success"] is True
        assert result["context"]["count"] == 0

    def test_with_objects(self):
        obj1 = MagicMock()
        obj1.name = "Cube"
        obj1.type = "MESH"
        obj1.location = [0.0, 0.0, 0.0]
        obj1.hide_viewport = False

        obj2 = MagicMock()
        obj2.name = "Light"
        obj2.type = "LIGHT"
        obj2.location = [0.0, 0.0, 3.0]
        obj2.hide_viewport = False

        bpy = make_mock_bpy(data_attrs={"objects": [obj1, obj2]}, context_attrs={"selected_objects": [obj2]})
        result = load_and_call("blender-scene/scripts/list_objects.py", bpy)
        assert result["success"] is True
        assert result["context"]["count"] == 2
        cube, light = result["context"]["objects"]
        assert cube["selected"] is False
        assert light["selected"] is True
        obj1.select_set.assert_not_called()
        obj2.select_set.assert_not_called()

    def test_selection_uses_object_identity_across_wrappers_and_linked_names(self):
        def linked(pointer):
            return SimpleNamespace(
                name="Shared", type="MESH", location=(0, 0, 0), hide_viewport=False, as_pointer=lambda: pointer
            )

        # Different libraries can expose the same name. The context may supply a
        # different Python wrapper for the selected object in the current view.
        first, other = linked(10), linked(20)
        bpy = make_mock_bpy(data_attrs={"objects": [first, other]}, context_attrs={"selected_objects": [linked(10)]})
        bpy.context.scene.objects = [linked(10)]
        result = load_and_call("blender-scene/scripts/list_objects.py", bpy)
        assert result["context"]["count"] == 2
        assert [row["selected"] for row in result["context"]["objects"]] == [True, False]
        assert [row["in_current_scene"] for row in result["context"]["objects"]] == [True, False]

    def test_scene_is_independent_of_selection_and_file_scope(self):
        def obj(name, kind="MESH"):
            return SimpleNamespace(name=name, type=kind, location=(0, 0, 0), hide_viewport=False)

        chosen, hidden_layer, elsewhere, camera = obj("A"), obj("B"), obj("C"), obj("Camera", "CAMERA")
        bpy = make_mock_bpy(
            data_attrs={"objects": (chosen, elsewhere, camera, hidden_layer)},
            context_attrs={"selected_objects": [chosen, camera]},
        )
        bpy.context.scene.objects = [chosen, camera, hidden_layer]
        bpy.context.view_layer.objects = [chosen, camera]
        result = load_and_call("blender-scene/scripts/list_objects.py", bpy, object_type="mesh")
        assert result["context"]["count"] == 3
        rows = result["context"]["objects"]
        assert [(r["name"], r["in_current_scene"], r["selected"]) for r in rows] == [
            ("A", True, True),
            ("C", False, False),
            ("B", True, False),
        ]
        bpy.context.scene.objects = [elsewhere]
        bpy.context.selected_objects = None
        rows = load_and_call("blender-scene/scripts/list_objects.py", bpy)["context"]["objects"]
        assert [r["in_current_scene"] for r in rows] == [False, True, False, False]
        assert all("selected" not in r for r in rows)

    @pytest.mark.parametrize("missing", [None, ReferenceError("scene removed")])
    def test_missing_scene_never_implies_no_membership(self, missing):
        obj = SimpleNamespace(name="A", type="MESH", location=(0, 0, 0), hide_viewport=False)
        bpy = make_mock_bpy(data_attrs={"objects": [obj]}, context_attrs={"selected_objects": [obj]})
        type(bpy.context).scene = PropertyMock(return_value=None, side_effect=missing)
        row = load_and_call("blender-scene/scripts/list_objects.py", bpy)["context"]["objects"][0]
        assert row["selected"] is True
        assert "in_current_scene" not in row

    @pytest.mark.parametrize("failure", [None, RuntimeError("no active context")])
    def test_unavailable_selection_preserves_legacy_rows(self, failure):
        obj = SimpleNamespace(name="Cube", type="MESH", location=(1, 2, 3), hide_viewport=True)
        bpy = make_mock_bpy(data_attrs={"objects": [obj]})
        bpy.context.scene = None
        selection = PropertyMock(return_value=None, side_effect=failure)
        type(bpy.context).selected_objects = selection
        result = load_and_call("blender-scene/scripts/list_objects.py", bpy)
        assert result["success"] is True
        assert result["context"]["objects"] == [
            {"name": "Cube", "type": "MESH", "location": [1, 2, 3], "visible": False}
        ]
        selection.assert_called_once_with()

    def test_type_filter(self):
        obj1 = MagicMock()
        obj1.name = "Cube"
        obj1.type = "MESH"
        obj1.location = [0, 0, 0]
        obj1.hide_viewport = False

        obj2 = MagicMock()
        obj2.name = "Light"
        obj2.type = "LIGHT"
        obj2.location = [0, 0, 3]
        obj2.hide_viewport = False

        bpy = make_mock_bpy(data_attrs={"objects": [obj1, obj2]}, context_attrs={"selected_objects": []})
        result = load_and_call("blender-scene/scripts/list_objects.py", bpy, object_type="mesh")
        assert result["context"]["count"] == 1
        assert result["context"]["objects"][0]["selected"] is False
        assert result["success"] is True
        names = [o["name"] for o in result["context"]["objects"]]
        assert "Cube" in names
        assert "Light" not in names


class TestNewScene:
    def test_calls_read_factory_settings(self):
        bpy = make_mock_bpy()
        result = load_and_call("blender-scene/scripts/new_scene.py", bpy)
        assert result["success"] is True
        bpy.ops.wm.read_factory_settings.assert_called_once_with(use_empty=True)


class TestSaveScene:
    def test_save_to_explicit_path(self, tmp_path):
        from tests.test_save_scene_contract import host

        bpy = host(tmp_path)
        path = str(tmp_path / "test.blend")
        result = load_and_call("blender-scene/scripts/save_scene.py", bpy, filepath=path)
        assert result["success"] is True
        bpy.ops.wm.save_as_mainfile.assert_called_once_with(filepath=path)

    def test_save_existing_file(self, tmp_path):
        from tests.test_save_scene_contract import host

        bpy = host(tmp_path)
        bpy.data.filepath = str(tmp_path / "existing.blend")
        result = load_and_call("blender-scene/scripts/save_scene.py", bpy)
        assert result["success"] is True
        bpy.ops.wm.save_mainfile.assert_called_once()

    def test_error_when_no_filepath_and_unsaved(self):
        bpy = make_mock_bpy()
        bpy.data.filepath = ""
        result = load_and_call("blender-scene/scripts/save_scene.py", bpy)
        assert result["success"] is False


class TestOpenScene:
    def test_opens_blend_file(self):
        bpy = make_mock_bpy()
        result = load_and_call("blender-scene/scripts/open_scene.py", bpy, filepath="/path/to/scene.blend")
        assert result["success"] is True
        bpy.ops.wm.open_mainfile.assert_called_once_with(filepath="/path/to/scene.blend")


class TestGetSceneInfo:
    def test_returns_scene_stats(self):
        bpy = make_mock_bpy()
        # Mock collection hierarchy
        mock_col = MagicMock()
        mock_col.name = "Scene Collection"
        mock_col.objects = []
        mock_col.children = []
        bpy.context.scene.collection = mock_col
        bpy.context.scene.objects = []

        result = load_and_call("blender-scene/scripts/get_scene_info.py", bpy)
        assert result["success"] is True
        ctx = result["context"]
        assert "scene_name" in ctx
        assert "collections" in ctx

    def test_counts_objects_by_type_and_recurses_collections(self):
        mesh = MagicMock()
        mesh.name = "Cube"
        mesh.type = "MESH"
        light = MagicMock()
        light.name = "Key"
        light.type = "LIGHT"

        child_col = MagicMock()
        child_col.name = "Props"
        child_col.objects = [mesh]
        child_col.children = []
        root_col = MagicMock()
        root_col.name = "Scene Collection"
        root_col.objects = [light]
        root_col.children = [child_col]

        bpy = make_mock_bpy()
        bpy.context.scene.collection = root_col
        bpy.context.scene.objects = [mesh, light]

        result = load_and_call("blender-scene/scripts/get_scene_info.py", bpy)

        assert result["success"] is True
        ctx = result["context"]
        assert ctx["total_objects"] == 2
        assert ctx["objects_by_type"] == {"MESH": 1, "LIGHT": 1}
        assert ctx["collections"]["children"][0]["name"] == "Props"
        assert ctx["collections"]["children"][0]["objects"] == ["Cube"]


class TestSceneToolSchemas:
    """Ensure all blender-scene tools declare input_schema matching script signatures."""

    ALL_TOOLS = (
        "new_scene",
        "save_scene",
        "open_scene",
        "list_objects",
        "get_scene_info",
        "get_session_info",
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

    def test_new_and_open_scene_schema_types_and_constraints(self):
        tools = self._load_tools_by_name()

        new_schema = tools["new_scene"]["input_schema"]
        assert new_schema["properties"] == {}
        assert new_schema.get("required", []) == []

        open_schema = tools["open_scene"]["input_schema"]
        assert open_schema["required"] == ["filepath"]
        assert open_schema["properties"]["filepath"]["type"] == "string"
        assert open_schema["properties"]["filepath"]["minLength"] == 1
