"""list_grease_pencil_objects entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_ops import list_grease_pencil_objects


@skill_entry
def main(**kwargs) -> dict:
    return list_grease_pencil_objects(**kwargs)
