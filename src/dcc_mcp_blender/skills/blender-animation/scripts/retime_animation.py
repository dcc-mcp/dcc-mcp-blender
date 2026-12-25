"""Retime keyframes in a bounded frame range with readback."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._animation_data_ops import retime_animation


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`retime_animation`."""
    return retime_animation(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
