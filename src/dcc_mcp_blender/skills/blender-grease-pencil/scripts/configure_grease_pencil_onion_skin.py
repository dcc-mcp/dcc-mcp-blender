"""configure_grease_pencil_onion_skin entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_edit_ops import configure_grease_pencil_onion_skin


@skill_entry
def main(**kwargs) -> dict:
    return configure_grease_pencil_onion_skin(**kwargs)
