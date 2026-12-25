"""set_mask_feather entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._mask_ops import set_mask_feather


@skill_entry
def main(**kwargs) -> dict:
    return set_mask_feather(**kwargs)
