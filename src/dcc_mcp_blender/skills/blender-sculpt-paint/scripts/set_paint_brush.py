"""Configure the active paint brush without running stroke operations."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_paint_brush


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_paint_brush`."""
    return set_paint_brush(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
