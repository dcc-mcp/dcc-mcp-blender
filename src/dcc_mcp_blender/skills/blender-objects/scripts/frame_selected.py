"""Frame one verified selected Blender object in the active 3D View."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._viewport_ops import frame_selected


@skill_entry
def main(**kwargs) -> dict:
    """Entry point for typed viewport framing."""
    return frame_selected(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
