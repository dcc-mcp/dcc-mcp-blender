"""configure_asset_library entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._asset_browser_ops import configure_asset_library


@skill_entry
def main(**kwargs) -> dict:
    return configure_asset_library(**kwargs)
