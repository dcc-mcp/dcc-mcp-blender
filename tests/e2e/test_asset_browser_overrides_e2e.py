"""Focused real headless Blender E2E smoke tests for Asset Browser and library overrides."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

bpy = pytest.importorskip("bpy")
pytestmark = pytest.mark.e2e

from dcc_mcp_blender import _asset_browser_ops as ab_ops  # noqa: E402
from dcc_mcp_blender import _library_override_ops as lo_ops  # noqa: E402


def test_asset_catalog_mark_link_override_and_missing_library_e2e(tmp_path):
    """Build real .blend fixtures covering catalog metadata, linked collection, override, and missing lib."""
    lib_dir = tmp_path / "asset_lib"
    lib_dir.mkdir()
    src_blend = lib_dir / "source_prop.blend"

    # 1. Author source library fixture with a marked asset collection + catalog
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cat_uuid = str(uuid.uuid4())
    cat_res = ab_ops.upsert_asset_catalog(
        catalog_path="Props/Test",
        catalog_uuid=cat_uuid,
        simple_name="Test Props",
        library_path=str(lib_dir),
    )
    assert cat_res["success"], cat_res

    mesh = bpy.data.meshes.new("CrateMesh")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    mesh.update()
    obj = bpy.data.objects.new("CrateObj", mesh)
    col = bpy.data.collections.new("CrateCol")
    col.objects.link(obj)
    bpy.context.scene.collection.children.link(col)

    mark_res = ab_ops.mark_datablock_asset(
        data_type="collections",
        name="CrateCol",
        description="Fixture crate collection",
        author="SmokeTest",
        catalog_id=cat_uuid,
        tags=["fixture", "prop"],
    )
    assert mark_res["success"], mark_res
    assert mark_res["context"]["asset"]["is_asset"] is True
    assert mark_res["context"]["source_library"]["is_linked"] is False
    bpy.ops.wm.save_as_mainfile(filepath=str(src_blend))

    # 2. Verify catalog readback in a fresh empty scene
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cats = ab_ops.list_asset_catalogs(library_path=str(lib_dir))
    assert cats["success"], cats
    assert any(entry["uuid"] == cat_uuid for entry in cats["context"]["catalogs"])

    # 3. Link collection with ownership readback, instantiate, and create local override
    imported = lo_ops.import_library_hierarchy(
        filepath=str(src_blend),
        mode="link",
        data_type="collections",
        names=["CrateCol"],
        link_to_scene=True,
        create_override=False,
    )
    assert imported["success"], imported
    item = imported["context"]["items"][0]
    assert item["source_library"]["is_linked"] is True
    assert item["source_library"]["library_name"] == "source_prop.blend"
    assert item["local_override"]["is_local_data"] is False

    ov = lo_ops.create_library_override(data_type="collections", name="CrateCol", create_hierarchy=True)
    assert ov["success"], ov
    assert ov["context"]["source_library"]["library_name"] == "source_prop.blend"
    assert ov["context"]["local_override"]["is_override"] is True

    # 4. Inspect linked libraries and confirm destructive operations fail closed
    ov_name = ov["context"]["local_override"]["local_name"]
    assert lo_ops.clear_library_override("collections", ov_name)["success"] is False
    assert lo_ops.make_datablock_local("collections", ov_name)["success"] is False

    resync_res = lo_ops.resync_library_override("collections", ov_name)
    assert resync_res["success"], resync_res

    reset_res = lo_ops.reset_library_override("collections", ov_name, confirm_reset=True)
    assert reset_res["success"], reset_res

    inspected = lo_ops.inspect_linked_libraries()
    assert inspected["success"], inspected
    assert inspected["context"]["count"] >= 1
    assert inspected["context"]["missing_library_count"] == 0

    # 5. Simulate missing library path and verify unresolved reporting
    for lib in bpy.data.libraries:
        if Path(bpy.path.abspath(lib.filepath)).name == "source_prop.blend":
            lib.filepath = str(tmp_path / "missing_source_prop.blend")
    missing_report = lo_ops.inspect_linked_libraries()
    assert missing_report["success"], missing_report
    assert missing_report["context"]["missing_library_count"] >= 1
    assert missing_report["context"]["unresolved_count"] >= 1
