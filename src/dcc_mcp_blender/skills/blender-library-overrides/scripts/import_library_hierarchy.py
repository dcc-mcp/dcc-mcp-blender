"""import_library_hierarchy entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._library_override_ops import import_library_hierarchy


@skill_entry
def main(**kwargs) -> dict:
    return import_library_hierarchy(**kwargs)
