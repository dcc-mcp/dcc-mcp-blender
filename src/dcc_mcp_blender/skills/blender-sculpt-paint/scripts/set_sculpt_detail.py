"""Configure sculpt detail settings on the live ``tool_settings.sculpt`` RNA."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_sculpt_detail


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_sculpt_detail`."""
    return set_sculpt_detail(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
