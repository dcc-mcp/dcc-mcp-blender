"""create_mask_spline entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._mask_ops import create_mask_spline


@skill_entry
def main(**kwargs) -> dict:
    return create_mask_spline(**kwargs)
