"""Check that a local review image is a complete PNG."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._modeling_quality import inspect_image_integrity as _inspect


@skill_entry
def main(**kwargs) -> dict:
    """Entry point for the image integrity tool."""
    return _inspect(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
