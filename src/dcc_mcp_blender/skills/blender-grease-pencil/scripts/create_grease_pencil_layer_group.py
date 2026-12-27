"""create_grease_pencil_layer_group entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_edit_ops import create_grease_pencil_layer_group


@skill_entry
def main(**kwargs) -> dict:
    return create_grease_pencil_layer_group(**kwargs)
