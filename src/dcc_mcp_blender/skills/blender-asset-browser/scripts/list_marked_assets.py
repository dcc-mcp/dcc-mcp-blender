"""list_marked_assets entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._asset_browser_ops import list_marked_assets


@skill_entry
def main(**kwargs) -> dict:
    return list_marked_assets(**kwargs)
