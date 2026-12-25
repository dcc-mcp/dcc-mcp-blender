"""create_mask_layer entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._mask_ops import create_mask_layer


@skill_entry
def main(**kwargs) -> dict:
    return create_mask_layer(**kwargs)
