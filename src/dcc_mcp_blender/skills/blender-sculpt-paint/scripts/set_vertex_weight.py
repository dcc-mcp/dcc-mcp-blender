"""Boundedly edit vertex group weights on a mesh in WEIGHT_PAINT mode."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_vertex_weight


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_vertex_weight`."""
    return set_vertex_weight(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
