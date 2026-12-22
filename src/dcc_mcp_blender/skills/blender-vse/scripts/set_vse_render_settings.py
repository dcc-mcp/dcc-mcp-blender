"""set_vse_render_settings entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._vse_render_ops import set_vse_render_settings


@skill_entry
def main(**kwargs) -> dict:
    return set_vse_render_settings(**kwargs)
