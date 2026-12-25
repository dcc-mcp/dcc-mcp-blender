"""Summarize scene compositor tree, render-layer inputs, outputs, groups, and routing issues."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._compositor_ops import get_compositor_summary


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`get_compositor_summary`."""
    return get_compositor_summary(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
