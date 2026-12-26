"""Screen sampled cloth motion."""

from __future__ import annotations

from dcc_mcp_core.skill import run_main, skill_entry

from dcc_mcp_blender._motion_audit import audit_cloth_motion


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`audit_cloth_motion`."""
    return audit_cloth_motion(**kwargs)


if __name__ == "__main__":
    run_main(main)
