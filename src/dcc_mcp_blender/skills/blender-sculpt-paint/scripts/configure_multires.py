"""Update levels and crease options on an existing MULTIRES modifier."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import configure_multires


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`configure_multires`."""
    return configure_multires(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
