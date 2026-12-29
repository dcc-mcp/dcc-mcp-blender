"""Tests for the blender-geometry skill."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from conftest import load_and_call, make_mock_bpy


def test_create_sphere_calls_bpy_operator():
    active = SimpleNamespace(name="Sphere", data=SimpleNamespace(name="Sphere"))
    mock_bpy = make_mock_bpy(context_attrs={"active_object": active})

    result = load_and_call(
        "blender-geometry/scripts/create_sphere.py",
        mock_bpy,
        radius=2.5,
        name="CI Sphere",
        location=[1.0, 2.0, 3.0],
    )

    assert result["success"] is True
    assert result["context"]["object_name"] == "CI Sphere"
    assert result["context"]["thread_ident"] > 0
    mock_bpy.ops.mesh.primitive_uv_sphere_add.assert_called_once_with(radius=2.5, location=[1.0, 2.0, 3.0])


def test_create_sphere_uses_context_object_fallback():
    active = SimpleNamespace(name="Sphere", data=SimpleNamespace(name="Sphere"))
    mock_bpy = make_mock_bpy(context_attrs={"active_object": None, "object": active})

    result = load_and_call(
        "blender-geometry/scripts/create_sphere.py",
        mock_bpy,
        radius=1.5,
        name="Fallback Sphere",
    )

    assert result["success"] is True
    assert result["context"]["object_name"] == "Fallback Sphere"


def test_save_blend_calls_save_as_mainfile():
    mock_bpy = make_mock_bpy()

    result = load_and_call("blender-geometry/scripts/save_blend.py", mock_bpy, path="/tmp/out.blend")

    assert result["success"] is True
    assert result["context"]["filepath"] == "/tmp/out.blend"
    mock_bpy.ops.wm.save_as_mainfile.assert_called_once_with(filepath="/tmp/out.blend")


def test_file_exists_reports_size(tmp_path):
    target = tmp_path / "asset.fbx"
    target.write_bytes(b"fbx")

    result = load_and_call("blender-geometry/scripts/file_exists.py", None, path=str(target))

    assert result["success"] is True
    assert result["context"]["exists"] is True
    assert result["context"]["size"] == 3


def test_export_fbx_calls_export_scene(tmp_path):
    mock_bpy = make_mock_bpy()
    mock_bpy.ops.export_scene = MagicMock()

    target = tmp_path / "out.fbx"

    def write_fbx(filepath, **_kwargs):
        Path(filepath).write_bytes(b"fbx")
        return {"FINISHED"}

    mock_bpy.ops.export_scene.fbx.side_effect = write_fbx
    result = load_and_call("blender-geometry/scripts/export_fbx.py", mock_bpy, path=str(target))

    assert result["success"] is True
    mock_bpy.ops.export_scene.fbx.assert_called_once()
    _, kwargs = mock_bpy.ops.export_scene.fbx.call_args
    assert Path(kwargs["filepath"]).name == "out.fbx"
    assert kwargs["use_selection"] is False


def test_export_obj_prefers_blender_3_plus_operator(tmp_path):
    mock_bpy = make_mock_bpy()

    def write_obj(filepath, **_kwargs):
        Path(filepath).write_text("obj", encoding="utf-8")
        return {"FINISHED"}

    mock_bpy.ops.wm.obj_export.side_effect = write_obj
    out_path = tmp_path / "out.obj"

    result = load_and_call("blender-geometry/scripts/export_obj.py", mock_bpy, path=str(out_path))

    assert result["success"] is True
    mock_bpy.ops.wm.obj_export.assert_called_once_with(filepath=str(out_path), export_selected_objects=False)


def test_export_obj_reports_native_context_failure(tmp_path):
    mock_bpy = make_mock_bpy()
    mock_bpy.ops.wm.obj_export.side_effect = RuntimeError("context is incorrect")
    mesh = SimpleNamespace(
        vertices=[
            SimpleNamespace(co=(0.0, 0.0, 0.0)),
            SimpleNamespace(co=(1.0, 0.0, 0.0)),
            SimpleNamespace(co=(0.0, 1.0, 0.0)),
        ],
        polygons=[SimpleNamespace(vertices=[0, 1, 2])],
    )
    mock_bpy.data.objects = [SimpleNamespace(name="Triangle", type="MESH", data=mesh)]
    out_path = tmp_path / "fallback.obj"

    result = load_and_call("blender-geometry/scripts/export_obj.py", mock_bpy, path=str(out_path))

    assert result["success"] is False
    assert not out_path.exists()
    mock_bpy.ops.wm.obj_export.assert_called_once()


def test_export_obj_reports_missing_native_output(tmp_path):
    mock_bpy = make_mock_bpy()
    mock_bpy.ops.wm.obj_export.return_value = {"FINISHED"}
    mesh = SimpleNamespace(
        vertices=[
            SimpleNamespace(co=(0.0, 0.0, 0.0)),
            SimpleNamespace(co=(1.0, 0.0, 0.0)),
            SimpleNamespace(co=(0.0, 1.0, 0.0)),
        ],
        polygons=[SimpleNamespace(vertices=[0, 1, 2])],
    )
    mock_bpy.data.objects = [SimpleNamespace(name="Triangle", type="MESH", data=mesh)]
    out_path = tmp_path / "fallback.obj"

    result = load_and_call("blender-geometry/scripts/export_obj.py", mock_bpy, path=str(out_path))

    assert result["success"] is False
    assert not out_path.exists()


class TestGeometryToolSchemas:
    """Ensure all blender-geometry tools declare input_schema matching script signatures."""

    ALL_TOOLS = (
        "create_sphere",
        "save_blend",
        "file_exists",
        "export_fbx",
        "export_obj",
    )

    CORE_TOOLS = (
        "create_sphere",
        "save_blend",
        "file_exists",
    )

    @staticmethod
    def _load_tools_by_name():
        import yaml

        tools_path = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "dcc_mcp_blender"
            / "skills"
            / "blender-geometry"
            / "tools.yaml"
        )
        data = yaml.safe_load(tools_path.read_text(encoding="utf-8"))
        return {entry["name"]: entry for entry in data["tools"]}

    @staticmethod
    def _script_signature(tool_name: str):
        import ast

        script_path = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "dcc_mcp_blender"
            / "skills"
            / "blender-geometry"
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

        sphere_props = tools["create_sphere"]["input_schema"]["properties"]
        assert sphere_props["radius"]["type"] == "number"
        assert sphere_props["radius"]["default"] == 1.0
        assert sphere_props["name"]["type"] == "string"
        assert sphere_props["name"]["minLength"] == 1
        assert sphere_props["location"] == {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": {"type": "number"},
            "description": "Optional [X, Y, Z] world location. Defaults to [0.0, 0.0, 0.0].",
        }

        save_props = tools["save_blend"]["input_schema"]["properties"]
        assert save_props["path"]["type"] == "string"
        assert save_props["path"]["minLength"] == 1

        exists_props = tools["file_exists"]["input_schema"]["properties"]
        assert exists_props["path"]["type"] == "string"
        assert exists_props["path"]["minLength"] == 1
