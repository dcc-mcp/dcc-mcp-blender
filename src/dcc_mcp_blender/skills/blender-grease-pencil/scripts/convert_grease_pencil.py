"""convert_grease_pencil entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_edit_ops import convert_grease_pencil


@skill_entry
def main(**kwargs) -> dict:
    return convert_grease_pencil(**kwargs)
