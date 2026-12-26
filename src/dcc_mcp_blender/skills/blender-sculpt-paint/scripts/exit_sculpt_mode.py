"""Return a mesh object to OBJECT mode."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import exit_sculpt_mode


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`exit_sculpt_mode`."""
    return exit_sculpt_mode(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
