"""update_datablock_asset_metadata entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._asset_browser_ops import update_datablock_asset_metadata


@skill_entry
def main(**kwargs) -> dict:
    return update_datablock_asset_metadata(**kwargs)
