"""list_masks entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._mask_ops import list_masks


@skill_entry
def main(**kwargs) -> dict:
    return list_masks(**kwargs)
