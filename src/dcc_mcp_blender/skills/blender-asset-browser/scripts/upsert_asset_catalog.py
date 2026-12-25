"""upsert_asset_catalog entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._asset_browser_ops import upsert_asset_catalog


@skill_entry
def main(**kwargs) -> dict:
    return upsert_asset_catalog(**kwargs)
