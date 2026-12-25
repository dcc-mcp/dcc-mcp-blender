"""make_datablock_local entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._library_override_ops import make_datablock_local


@skill_entry
def main(**kwargs) -> dict:
    return make_datablock_local(**kwargs)
