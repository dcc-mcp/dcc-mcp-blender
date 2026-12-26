"""Apply a bounded sculpt mask edit or mask operator in SCULPT mode."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_sculpt_mask


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_sculpt_mask`."""
    return set_sculpt_mask(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
