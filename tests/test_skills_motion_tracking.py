"""Validate blender-motion-tracking and blender-masking tool metadata and entrypoints."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

SKILLS_ROOT = Path(__file__).parent.parent / "src" / "dcc_mcp_blender" / "skills"


def _check_skill(skill_name, expected_count, destructive_names):
    skill_dir = SKILLS_ROOT / skill_name
    tools = yaml.safe_load((skill_dir / "tools.yaml").read_text(encoding="utf-8"))["tools"]
    names = [tool["name"] for tool in tools]
    assert len(names) == len(set(names)) == expected_count
    for tool in tools:
        source = skill_dir / tool["source_file"]
        assert source.is_file(), tool["name"]
        text = source.read_text(encoding="utf-8")
        assert "def main(" in text and "@skill_entry" in text
        assert "import bpy" not in text and "from bpy" not in text
        assert tool["read_only"] is bool(tool["read_only"])
        assert tool["destructive"] is (tool["name"] in destructive_names), tool["name"]
        assert tool["input_schema"]["type"] == "object"
        assert tool["annotations"]["read_only_hint"] is tool["read_only"]
        assert tool["annotations"]["destructive_hint"] is tool["destructive"]


def test_motion_tracking_skill_declares_all_tools():
    _check_skill(
        "blender-motion-tracking",
        22,
        {"remove_movie_clip", "delete_tracking_marker", "clear_tracking_solution"},
    )


def test_masking_skill_declares_all_tools():
    _check_skill(
        "blender-masking",
        12,
        {"remove_mask", "remove_mask_layer"},
    )


def test_skill_scripts_import_outside_blender():
    """Skill entry wrappers must not import bpy at module scope."""
    for skill_name in ("blender-motion-tracking", "blender-masking"):
        scripts_dir = SKILLS_ROOT / skill_name / "scripts"
        for script in sorted(scripts_dir.glob("*.py")):
            spec = importlib.util.spec_from_file_location(
                "{}_{}".format(skill_name.replace("-", "_"), script.stem),
                str(script),
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            assert callable(module.main)
