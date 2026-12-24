"""Validate blender-vse tool metadata against the bundled script entry points."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

SKILL_DIR = Path(__file__).parent.parent / "src" / "dcc_mcp_blender" / "skills" / "blender-vse"


def test_vse_skill_declares_all_tools_and_entrypoints():
    tools = yaml.safe_load((SKILL_DIR / "tools.yaml").read_text(encoding="utf-8"))["tools"]
    names = [tool["name"] for tool in tools]
    assert len(names) == len(set(names)) == 10
    for tool in tools:
        source = SKILL_DIR / tool["source_file"]
        assert source.is_file(), tool["name"]
        text = source.read_text(encoding="utf-8")
        assert "def main(" in text and "@skill_entry" in text
        assert tool["read_only"] is bool(tool["read_only"])
        assert tool["destructive"] is False or tool["name"] == "remove_vse_strip"
        assert tool["input_schema"]["type"] == "object"


def test_vse_skill_scripts_import_outside_blender():
    """Skill entry wrappers must not import bpy at module scope."""
    for script in (SKILL_DIR / "scripts").glob("*.py"):
        spec = importlib.util.spec_from_file_location("vse_script_" + script.stem, str(script))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert callable(module.main)
