"""Read active brush, symmetry, automasking, and detail settings."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import get_sculpt_settings


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`get_sculpt_settings`."""
    return get_sculpt_settings(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
