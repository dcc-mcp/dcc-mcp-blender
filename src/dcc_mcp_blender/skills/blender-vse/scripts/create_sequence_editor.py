"""create_sequence_editor entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._vse_ops import create_sequence_editor


@skill_entry
def main(**kwargs) -> dict:
    return create_sequence_editor(**kwargs)
