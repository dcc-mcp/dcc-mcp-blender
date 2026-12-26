"""Gateway-facing contracts for side-effect-free Blender inspection tools."""

from __future__ import annotations

import pytest
import yaml
from jsonschema import Draft7Validator

from tests.conftest import SKILLS_ROOT


@pytest.mark.parametrize(
    ("skill", "name"),
    [
        ("blender-scene", "get_session_info"),
        ("blender-scene", "get_scene_info"),
        ("blender-materials", "list_materials"),
    ],
)
def test_no_argument_inspections_publish_read_only_hints(skill, name):
    document = yaml.safe_load((SKILLS_ROOT / skill / "tools.yaml").read_text(encoding="utf-8"))
    tool = next(entry for entry in document["tools"] if entry["name"] == name)
    hints = tool["annotations"]
    assert hints["read_only_hint"] is tool["read_only"] is True
    assert hints["destructive_hint"] is tool["destructive"] is False
    assert hints["idempotent_hint"] is tool["idempotent"] is True
    assert hints["open_world_hint"] is False
    schema = Draft7Validator(tool["input_schema"])
    assert schema.is_valid({})
    assert not schema.is_valid({"target": "other"})


@pytest.mark.parametrize(("skill", "name"), [("blender-scene", "save_scene"), ("blender-materials", "delete_material")])
def test_inspection_hints_do_not_apply_to_writes(skill, name):
    document = yaml.safe_load((SKILLS_ROOT / skill / "tools.yaml").read_text(encoding="utf-8"))
    tool = next(entry for entry in document["tools"] if entry["name"] == name)
    assert tool["read_only"] is False
    assert tool.get("annotations", {}).get("read_only_hint") is not True
