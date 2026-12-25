"""Add, update, or remove an F-curve modifier on an Action."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._animation_data_ops import set_action_fcurve_modifier


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_action_fcurve_modifier`."""
    return set_action_fcurve_modifier(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
