"""Adjust sculpt face sets with bounded data edits or supported operators."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_sculpt_face_sets


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_sculpt_face_sets`."""
    return set_sculpt_face_sets(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
