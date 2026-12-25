"""Inspect detailed metadata for a loaded image data-block."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._image_light_ops import inspect_image


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`inspect_image`."""
    return inspect_image(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
