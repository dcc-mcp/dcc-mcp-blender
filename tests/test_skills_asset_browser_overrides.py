"""Validate blender-asset-browser and blender-library-overrides skill contracts."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Dict, List

import yaml

SKILLS_ROOT = Path(__file__).parent.parent / "src" / "dcc_mcp_blender" / "skills"
ASSET_BROWSER_DIR = SKILLS_ROOT / "blender-asset-browser"
LIBRARY_OVERRIDES_DIR = SKILLS_ROOT / "blender-library-overrides"


def _load_tools(skill_dir: Path) -> List[Dict]:
    return yaml.safe_load((skill_dir / "tools.yaml").read_text(encoding="utf-8"))["tools"]


def test_asset_browser_skill_declares_all_tools_and_entrypoints():
    tools = _load_tools(ASSET_BROWSER_DIR)
    names = [tool["name"] for tool in tools]
    assert len(names) == len(set(names)) == 9
    for tool in tools:
        source = ASSET_BROWSER_DIR / tool["source_file"]
        assert source.is_file(), tool["name"]
        text = source.read_text(encoding="utf-8")
        assert "def main(" in text and "@skill_entry" in text
        assert tool["input_schema"]["type"] == "object"
        if tool["name"] == "clear_datablock_asset":
            assert tool["destructive"] is True
            assert tool["annotations"]["destructive_hint"] is True
            assert "confirm_clear" in tool["input_schema"]["required"]
        else:
            assert tool["destructive"] is False


def test_library_overrides_skill_declares_all_tools_and_entrypoints():
    tools = _load_tools(LIBRARY_OVERRIDES_DIR)
    names = [tool["name"] for tool in tools]
    assert len(names) == len(set(names)) == 9
    destructive_tools = {
        "resync_library_override",
        "reset_library_override",
        "clear_library_override",
        "make_datablock_local",
    }
    unconditional_confirm_required = {
        "reset_library_override": "confirm_reset",
        "clear_library_override": "confirm_clear",
        "make_datablock_local": "confirm_make_local",
    }
    for tool in tools:
        source = LIBRARY_OVERRIDES_DIR / tool["source_file"]
        assert source.is_file(), tool["name"]
        text = source.read_text(encoding="utf-8")
        assert "def main(" in text and "@skill_entry" in text
        assert tool["input_schema"]["type"] == "object"
        if tool["name"] in destructive_tools:
            assert tool["destructive"] is True
            assert tool["annotations"]["destructive_hint"] is True
        else:
            assert tool["destructive"] is False
        if tool["name"] in unconditional_confirm_required:
            assert unconditional_confirm_required[tool["name"]] in tool["input_schema"]["required"]
        if tool["name"] == "resync_library_override":
            assert "confirm_enforce" in tool["input_schema"]["properties"]


def test_new_skills_have_no_duplicate_tool_names_across_repo():
    owners = {}
    for tools_yaml in sorted(SKILLS_ROOT.glob("*/tools.yaml")):
        doc = yaml.safe_load(tools_yaml.read_text(encoding="utf-8")) or {}
        for tool in doc.get("tools", []):
            owners.setdefault(tool["name"], []).append(tools_yaml.parent.name)

    for skill_dir in (ASSET_BROWSER_DIR, LIBRARY_OVERRIDES_DIR):
        for tool in _load_tools(skill_dir):
            assert owners[tool["name"]] == [skill_dir.name], (
                tool["name"],
                owners[tool["name"]],
            )


def test_new_skill_scripts_import_outside_blender():
    """Skill entry wrappers must not import bpy at module scope."""
    for skill_dir in (ASSET_BROWSER_DIR, LIBRARY_OVERRIDES_DIR):
        for script in (skill_dir / "scripts").glob("*.py"):
            spec = importlib.util.spec_from_file_location(
                "skill_wrapper_{}_{}".format(skill_dir.name.replace("-", "_"), script.stem),
                str(script),
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            assert callable(module.main)
