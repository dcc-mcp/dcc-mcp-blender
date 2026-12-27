"""get_grease_pencil_capabilities entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_ops import get_grease_pencil_capabilities


@skill_entry
def main(**kwargs) -> dict:
    return get_grease_pencil_capabilities(**kwargs)
