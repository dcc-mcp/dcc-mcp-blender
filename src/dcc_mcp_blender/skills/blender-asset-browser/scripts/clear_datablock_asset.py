"""clear_datablock_asset entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._asset_browser_ops import clear_datablock_asset


@skill_entry
def main(**kwargs) -> dict:
    return clear_datablock_asset(**kwargs)
