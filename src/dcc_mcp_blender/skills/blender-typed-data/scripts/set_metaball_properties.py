"""Set metaball properties."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender import _typed_data_ops as ops


@skill_entry
def main(**kwargs) -> dict:
    bpy = ops._bpy()
    try:
        return getattr(ops, "set_metaball_properties")(bpy, kwargs)
    except ValueError as exc:
        return ops._error(str(exc), "invalid_arguments")
    except Exception as exc:
        return ops.skill_exception(exc, message=f"Typed data operation failed: {exc}")


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
