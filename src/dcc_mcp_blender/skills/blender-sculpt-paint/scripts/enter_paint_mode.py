"""Activate a mesh and enter VERTEX_PAINT, WEIGHT_PAINT, or TEXTURE_PAINT."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import enter_paint_mode


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`enter_paint_mode`."""
    return enter_paint_mode(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
