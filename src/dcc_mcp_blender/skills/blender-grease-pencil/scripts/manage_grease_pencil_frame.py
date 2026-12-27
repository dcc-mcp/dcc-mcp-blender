"""manage_grease_pencil_frame entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_edit_ops import manage_grease_pencil_frame


@skill_entry
def main(**kwargs) -> dict:
    return manage_grease_pencil_frame(**kwargs)
