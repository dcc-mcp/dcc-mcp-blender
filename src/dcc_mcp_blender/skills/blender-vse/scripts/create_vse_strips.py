"""create_vse_strips entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._vse_ops import create_vse_strips


@skill_entry
def main(**kwargs) -> dict:
    return create_vse_strips(**kwargs)
