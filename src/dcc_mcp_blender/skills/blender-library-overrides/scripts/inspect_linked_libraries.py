"""inspect_linked_libraries entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._library_override_ops import inspect_linked_libraries


@skill_entry
def main(**kwargs) -> dict:
    return inspect_linked_libraries(**kwargs)
