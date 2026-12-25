"""update_mask_spline_point entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._mask_ops import update_mask_spline_point


@skill_entry
def main(**kwargs) -> dict:
    return update_mask_spline_point(**kwargs)
