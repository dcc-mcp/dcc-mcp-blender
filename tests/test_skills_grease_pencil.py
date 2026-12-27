"""Validate blender-grease-pencil skill contract and discovery metadata."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Dict, List

import yaml

SKILLS_ROOT = Path(__file__).parent.parent / "src" / "dcc_mcp_blender" / "skills"
GREASE_PENCIL_DIR = SKILLS_ROOT / "blender-grease-pencil"

READ_ONLY_TOOLS = {
    "get_grease_pencil_capabilities",
    "list_grease_pencil_objects",
    "inspect_grease_pencil_object",
    "inspect_grease_pencil_layer",
}

MUTATING_TOOLS = {
    "create_grease_pencil_object",
    "create_grease_pencil_layer",
    "create_grease_pencil_layer_group",
    "update_grease_pencil_layer",
    "manage_grease_pencil_frame",
    "add_grease_pencil_stroke",
    "edit_grease_pencil_stroke",
    "duplicate_grease_pencil_stroke",
    "delete_grease_pencil_stroke",
    "assign_grease_pencil_material",
    "configure_grease_pencil_onion_skin",
    "convert_grease_pencil",
}

DESTRUCTIVE_TOOLS = {
    "manage_grease_pencil_frame",
    "delete_grease_pencil_stroke",
    "convert_grease_pencil",
}

EXPECTED_TOOLS = READ_ONLY_TOOLS | MUTATING_TOOLS

REQUIRED_ALIASES = {
    "grease pencil",
    "GPencil",
    "drawing",
    "stroke",
    "layer",
    "onion skin",
    "2D animation",
}


def _load_tools(skill_dir: Path) -> List[Dict]:
    return yaml.safe_load((skill_dir / "tools.yaml").read_text(encoding="utf-8"))["tools"]


def _load_frontmatter(skill_dir: Path) -> Dict:
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    _, body, _ = text.split("---", 2)
    return yaml.safe_load(body)


def test_grease_pencil_skill_declares_tools_and_annotations():
    tools = _load_tools(GREASE_PENCIL_DIR)
    names = [tool["name"] for tool in tools]
    assert len(names) == len(set(names)) == len(EXPECTED_TOOLS)
    assert set(names) == EXPECTED_TOOLS

    for tool in tools:
        source = GREASE_PENCIL_DIR / tool["source_file"]
        assert source.is_file(), tool["name"]
        text = source.read_text(encoding="utf-8")
        assert "def main(" in text and "@skill_entry" in text
        assert tool["input_schema"]["type"] == "object"
        if tool["name"] in READ_ONLY_TOOLS:
            assert tool["read_only"] is True
            assert tool["destructive"] is False
            assert tool["idempotent"] is True
            assert tool["annotations"]["read_only_hint"] is True
            assert tool["annotations"]["destructive_hint"] is False
            assert tool["annotations"]["idempotent_hint"] is True
        else:
            assert tool["read_only"] is False
            assert tool["annotations"]["read_only_hint"] is False
            expected_destructive = tool["name"] in DESTRUCTIVE_TOOLS
            assert tool["destructive"] is expected_destructive
            assert tool["annotations"]["destructive_hint"] is expected_destructive
        data_model_prop = tool["output_schema"]["properties"]["context"]["properties"]["data_model"]
        assert set(data_model_prop["enum"]) == {"legacy_gpencil", "grease_pencil_v3", "none"}


def test_grease_pencil_skill_declares_required_aliases():
    front = _load_frontmatter(GREASE_PENCIL_DIR)
    dcc_mcp = front["metadata"]["dcc-mcp"]
    aliases = set(dcc_mcp["search-aliases"])
    assert REQUIRED_ALIASES.issubset(aliases)
    assert dcc_mcp["recall-context"]["task_category"] == "edit_authoring"
    assert dcc_mcp["side-effects"]["modifies"] is True
    assert dcc_mcp["side-effects"]["creates"] is True
    assert dcc_mcp["side-effects"]["deletes"] is True


def test_grease_pencil_skill_has_no_duplicate_tool_names_across_repo():
    owners: Dict[str, List[str]] = {}
    for tools_yaml in sorted(SKILLS_ROOT.glob("*/tools.yaml")):
        doc = yaml.safe_load(tools_yaml.read_text(encoding="utf-8")) or {}
        for tool in doc.get("tools", []):
            owners.setdefault(tool["name"], []).append(tools_yaml.parent.name)

    for tool in _load_tools(GREASE_PENCIL_DIR):
        assert owners[tool["name"]] == [GREASE_PENCIL_DIR.name], (
            tool["name"],
            owners[tool["name"]],
        )


def test_grease_pencil_skill_scripts_import_outside_blender():
    """Skill entry wrappers must not import bpy at module scope."""
    for script in sorted((GREASE_PENCIL_DIR / "scripts").glob("*.py")):
        spec = importlib.util.spec_from_file_location(
            "skill_wrapper_blender_grease_pencil_{}".format(script.stem),
            str(script),
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert callable(module.main)
