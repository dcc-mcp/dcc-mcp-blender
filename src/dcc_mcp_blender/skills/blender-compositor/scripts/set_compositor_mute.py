"""Mute or unmute a compositor node or link branch."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._compositor_ops import set_compositor_mute


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`set_compositor_mute`."""
    return set_compositor_mute(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
