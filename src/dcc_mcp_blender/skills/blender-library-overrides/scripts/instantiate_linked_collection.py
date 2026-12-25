"""instantiate_linked_collection entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._library_override_ops import instantiate_linked_collection


@skill_entry
def main(**kwargs) -> dict:
    return instantiate_linked_collection(**kwargs)
