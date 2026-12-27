"""duplicate_grease_pencil_stroke entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_edit_ops import duplicate_grease_pencil_stroke


@skill_entry
def main(**kwargs) -> dict:
    return duplicate_grease_pencil_stroke(**kwargs)
