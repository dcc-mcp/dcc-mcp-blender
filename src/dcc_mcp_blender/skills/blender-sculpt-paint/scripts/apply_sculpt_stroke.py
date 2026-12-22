"""Validate and describe one bounded sculpt stroke job, separate from setup."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import apply_sculpt_stroke


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`apply_sculpt_stroke`."""
    return apply_sculpt_stroke(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
