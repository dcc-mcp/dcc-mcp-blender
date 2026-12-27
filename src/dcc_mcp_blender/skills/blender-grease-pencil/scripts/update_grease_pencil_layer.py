"""update_grease_pencil_layer entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_edit_ops import update_grease_pencil_layer


@skill_entry
def main(**kwargs) -> dict:
    return update_grease_pencil_layer(**kwargs)
