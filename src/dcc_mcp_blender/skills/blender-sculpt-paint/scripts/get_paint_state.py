"""Inspect paint mask and color attribute state for a mesh object."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import get_paint_state


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`get_paint_state`."""
    return get_paint_state(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
