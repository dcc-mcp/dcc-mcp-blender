"""Unit tests for blender-animation skill scripts (bpy mocked)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from tests.conftest import load_and_call, make_mock_bpy


class TestSetKeyframe:
    def test_inserts_default_paths(self):
        bpy = make_mock_bpy()
        obj = MagicMock()
        obj.name = "Cube"
        bpy.data.objects.get.return_value = obj
        bpy.context.scene.frame_current = 1

        result = load_and_call(
            "blender-animation/scripts/set_keyframe.py",
            bpy,
            object_name="Cube",
            frame=1,
        )
        assert result["success"] is True
        # Should have inserted keyframes for location, rotation_euler, scale
        assert obj.keyframe_insert.call_count == 3

    def test_custom_data_paths(self):
        bpy = make_mock_bpy()
        obj = MagicMock()
        bpy.data.objects.get.return_value = obj
        bpy.context.preferences.edit.keyframe_new_interpolation_type = "BEZIER"

        result = load_and_call(
            "blender-animation/scripts/set_keyframe.py",
            bpy,
            object_name="Cube",
            frame=10,
            data_paths=["location"],
            interpolation="LINEAR",
        )
        assert result["success"] is True
        assert obj.keyframe_insert.call_count == 1
        assert result["context"]["interpolation"] == "LINEAR"
        assert bpy.context.preferences.edit.keyframe_new_interpolation_type == "BEZIER"

    def test_applies_interpolation_to_inserted_key(self):
        bpy = make_mock_bpy()
        key = SimpleNamespace(co=(10.0, 1.0), interpolation="BEZIER")
        curve = SimpleNamespace(data_path="location", keyframe_points=[key])
        obj = MagicMock()
        obj.animation_data = SimpleNamespace(action=SimpleNamespace(fcurves=[curve]))
        bpy.data.objects.get.return_value = obj
        bpy.context.scene.frame_current = 10

        result = load_and_call(
            "blender-animation/scripts/set_keyframe.py",
            bpy,
            object_name="Cube",
            frame=10,
            data_paths=["location"],
            interpolation="LINEAR",
        )

        assert result["success"] is True
        assert key.interpolation == "LINEAR"

    def test_object_not_found(self):
        bpy = make_mock_bpy()
        bpy.data.objects.get.return_value = None

        result = load_and_call(
            "blender-animation/scripts/set_keyframe.py",
            bpy,
            object_name="Ghost",
        )
        assert result["success"] is False

    def test_explicit_frame_does_not_reevaluate_the_scene(self):
        """PIP-3582: evaluating before the insert overwrites the pose being keyed."""
        bpy = make_mock_bpy()
        obj = MagicMock()
        bpy.data.objects.get.return_value = obj
        bpy.context.scene.frame_current = 1
        bpy.context.scene.frame_set = MagicMock()

        result = load_and_call(
            "blender-animation/scripts/set_keyframe.py",
            bpy,
            object_name="Cube",
            frame=49,
            data_paths=["rotation_euler"],
        )

        assert result["success"] is True
        bpy.context.scene.frame_set.assert_not_called()
        obj.keyframe_insert.assert_called_once_with(data_path="rotation_euler", frame=49)
        assert result["context"]["frame"] == 49
        assert result["context"]["frame_current"] == 1

    def test_explicit_frame_keys_the_value_the_caller_just_set(self):
        """PIP-3582 regression: a second key must not inherit the first key's value."""
        bpy = make_mock_bpy()
        obj = MagicMock()
        bpy.data.objects.get.return_value = obj
        bpy.context.scene.frame_current = 49

        def _fake_frame_set(frame):
            # What Blender really does: the fcurve at `frame` overwrites the pose.
            obj.rotation_euler.z = 0.0

        bpy.context.scene.frame_set.side_effect = _fake_frame_set
        obj.rotation_euler.z = 6.283185307179586

        result = load_and_call(
            "blender-animation/scripts/set_keyframe.py",
            bpy,
            object_name="Cube",
            frame=49,
            data_paths=["rotation_euler"],
        )

        assert result["success"] is True
        # The pose survived; had the scene been re-evaluated it would be 0.0.
        assert obj.rotation_euler.z == 6.283185307179586

    def test_omitted_frame_uses_the_current_frame(self):
        bpy = make_mock_bpy()
        obj = MagicMock()
        bpy.data.objects.get.return_value = obj
        bpy.context.scene.frame_current = 17
        bpy.context.scene.frame_set = MagicMock()

        result = load_and_call(
            "blender-animation/scripts/set_keyframe.py",
            bpy,
            object_name="Cube",
            data_paths=["location"],
        )

        assert result["success"] is True
        bpy.context.scene.frame_set.assert_not_called()
        obj.keyframe_insert.assert_called_once_with(data_path="location", frame=17)


class TestSetFrameRange:
    def test_sets_start_and_end(self):
        bpy = make_mock_bpy()
        result = load_and_call("blender-animation/scripts/set_frame_range.py", bpy, start=1, end=120)
        assert result["success"] is True
        assert bpy.context.scene.frame_start == 1
        assert bpy.context.scene.frame_end == 120

    def test_invalid_range_returns_error(self):
        bpy = make_mock_bpy()
        result = load_and_call("blender-animation/scripts/set_frame_range.py", bpy, start=100, end=10)
        assert result["success"] is False


class TestGetFrameRange:
    def test_returns_frame_info(self):
        bpy = make_mock_bpy()
        bpy.context.scene.frame_start = 1
        bpy.context.scene.frame_end = 250
        bpy.context.scene.frame_current = 42

        result = load_and_call("blender-animation/scripts/get_frame_range.py", bpy)
        assert result["success"] is True
        ctx = result["context"]
        assert ctx["frame_start"] == 1
        assert ctx["frame_end"] == 250
        assert ctx["frame_current"] == 42


class TestSetCurrentFrame:
    def test_sets_frame(self):
        bpy = make_mock_bpy()
        bpy.context.scene.frame_set = MagicMock()
        bpy.context.scene.frame_current = 50

        result = load_and_call("blender-animation/scripts/set_current_frame.py", bpy, frame=50)
        assert result["success"] is True
        bpy.context.scene.frame_set.assert_called_once_with(50)


class TestAnimationToolSchemas:
    """Ensure all blender-animation tools declare input_schema matching script signatures."""

    ALL_TOOLS = (
        "set_keyframe",
        "set_frame_range",
        "get_frame_range",
        "set_current_frame",
        "get_keyframes",
        "set_pose_bone_keyframe",
        "delete_keyframes",
        "bake_animation",
        "list_animation_actions",
        "list_nla_tracks",
        "add_nla_track",
        "remove_nla_track",
        "add_nla_strip",
        "set_nla_strip",
        "remove_nla_strip",
        "list_action_fcurves",
        "set_action_fcurve_extrapolation",
        "manage_animation_action",
        "inspect_animation_fcurves",
        "set_action_fcurve_modifier",
        "set_nla_track",
        "manage_animation_data",
        "inspect_animation_dependencies",
        "retime_animation",
    )

    FRAME_TOOLS = (
        "set_frame_range",
        "get_frame_range",
        "set_current_frame",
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
            / "blender-animation"
            / "tools.yaml"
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
            / "blender-animation"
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

    def test_frame_tools_match_script_signatures(self):
        tools = self._load_tools_by_name()

        for tool_name in self.FRAME_TOOLS:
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

    def test_frame_tool_schema_types(self):
        tools = self._load_tools_by_name()

        set_range = tools["set_frame_range"]["input_schema"]
        assert set_range["required"] == ["start", "end"]
        assert set_range["properties"]["start"]["type"] == "integer"
        assert set_range["properties"]["end"]["type"] == "integer"

        get_range = tools["get_frame_range"]["input_schema"]
        assert get_range["properties"] == {}
        assert get_range.get("required", []) == []

        set_current = tools["set_current_frame"]["input_schema"]
        assert set_current["required"] == ["frame"]
        assert set_current["properties"]["frame"]["type"] == "integer"
