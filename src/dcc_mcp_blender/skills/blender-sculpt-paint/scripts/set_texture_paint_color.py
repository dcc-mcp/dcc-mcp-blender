"""Boundedly edit one pixel of a target image in TEXTURE_PAINT mode."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_texture_paint_color


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_texture_paint_color`."""
    return set_texture_paint_color(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
