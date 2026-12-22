"""List sculpt brushes loaded in the current Blender session."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import list_sculpt_brushes


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`list_sculpt_brushes`."""
    return list_sculpt_brushes(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
