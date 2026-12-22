"""get_vse_timeline entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._vse_ops import get_vse_timeline


@skill_entry
def main(**kwargs) -> dict:
    return get_vse_timeline(**kwargs)
