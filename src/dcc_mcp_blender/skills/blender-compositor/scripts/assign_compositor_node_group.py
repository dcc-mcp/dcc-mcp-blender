"""Assign a CompositorNodeTree node group to a compositor group node."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._compositor_ops import assign_compositor_node_group


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`assign_compositor_node_group`."""
    return assign_compositor_node_group(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
