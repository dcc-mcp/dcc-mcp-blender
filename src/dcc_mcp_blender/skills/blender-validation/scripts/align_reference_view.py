"""Align one bounded orthographic review camera for a fixed view."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._review_camera_ops import align_reference_view as _align


@skill_entry
def main(**kwargs) -> dict:
    """Entry point for the fixed-view camera alignment tool."""
    return _align(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
