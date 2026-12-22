"""Configure writable sculpt properties with version-aware RNA checks."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import set_sculpt_settings


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_sculpt_settings`."""
    return set_sculpt_settings(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
