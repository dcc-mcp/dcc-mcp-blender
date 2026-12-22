"""Activate a mesh object and enter SCULPT mode with optional brush selection."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import enter_sculpt_mode


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`enter_sculpt_mode`."""
    return enter_sculpt_mode(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
