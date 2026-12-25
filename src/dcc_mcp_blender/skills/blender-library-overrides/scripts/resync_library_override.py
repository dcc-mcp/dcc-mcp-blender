"""resync_library_override entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._library_override_ops import resync_library_override


@skill_entry
def main(**kwargs) -> dict:
    return resync_library_override(**kwargs)
