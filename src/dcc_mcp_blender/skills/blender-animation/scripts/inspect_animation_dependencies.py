"""Inspect timeline ranges, markers, drivers, and animation dependencies."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._animation_data_ops import inspect_animation_dependencies


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`inspect_animation_dependencies`."""
    return inspect_animation_dependencies(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
