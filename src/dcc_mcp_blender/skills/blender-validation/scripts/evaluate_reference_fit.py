"""Evaluate Blender modeling state against reference and fixed-view evidence."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._modeling_quality import export_reference_fit_report


@skill_entry
def main(**kwargs) -> dict:
    """Entry point for the reference-driven modeling quality tool."""
    return export_reference_fit_report(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
