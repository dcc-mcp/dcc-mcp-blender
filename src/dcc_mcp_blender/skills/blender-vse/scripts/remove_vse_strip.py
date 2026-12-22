"""remove_vse_strip entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._vse_ops import remove_vse_strip


@skill_entry
def main(**kwargs) -> dict:
    return remove_vse_strip(**kwargs)
