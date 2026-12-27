"""assign_grease_pencil_material entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_edit_ops import assign_grease_pencil_material


@skill_entry
def main(**kwargs) -> dict:
    return assign_grease_pencil_material(**kwargs)
