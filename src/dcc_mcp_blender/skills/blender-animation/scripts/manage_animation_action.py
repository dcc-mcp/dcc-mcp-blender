"""Manage Action lifecycle: create, rename, duplicate, assign, unassign, or remove."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._animation_data_ops import manage_animation_action


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`manage_animation_action`."""
    return manage_animation_action(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
