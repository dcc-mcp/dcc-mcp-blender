"""Read original-mesh edge intent."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._edge_intent_ops import inspect_mesh_edge_intent


@skill_entry
def main(**kwargs) -> dict:
    """Run the typed edge intent query."""
    return inspect_mesh_edge_intent(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
