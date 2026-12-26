"""inspect_grease_pencil_object entry point."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._grease_pencil_ops import inspect_grease_pencil_object


@skill_entry
def main(**kwargs) -> dict:
    return inspect_grease_pencil_object(**kwargs)
