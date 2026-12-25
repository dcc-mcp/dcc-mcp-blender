"""List reusable CompositorNodeTree node groups."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._compositor_ops import list_compositor_node_groups


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`list_compositor_node_groups`."""
    return list_compositor_node_groups(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
