"""Create or clear animation data on an object without deleting shared Actions."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._animation_data_ops import manage_animation_data


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`manage_animation_data`."""
    return manage_animation_data(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
