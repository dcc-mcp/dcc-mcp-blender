"""Validate fixed front, side, top, and three-quarter review captures."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._modeling_quality import evaluate_fixed_view_evidence as _evaluate


@skill_entry
def main(**kwargs) -> dict:
    """Entry point for the fixed-view evidence tool."""
    return _evaluate(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
