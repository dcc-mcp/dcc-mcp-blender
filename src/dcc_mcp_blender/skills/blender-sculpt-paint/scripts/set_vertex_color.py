"""Boundedly edit per-vertex color data on a mesh in VERTEX_PAINT mode."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_vertex_color


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_vertex_color`."""
    return set_vertex_color(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
