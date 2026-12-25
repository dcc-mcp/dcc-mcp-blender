"""Focused real headless Blender E2E tests for Asset Browser and library overrides."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

bpy = pytest.importorskip("bpy")
pytestmark = pytest.mark.e2e

from dcc_mcp_blender import _asset_browser_ops as ab_ops  # noqa: E402
from dcc_mcp_blender import _library_override_ops as lo_ops  # noqa: E402


def _make_crate_collection(name: str):
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    mesh.update()
    obj = bpy.data.objects.new(name + "Obj", mesh)
    col = bpy.data.collections.new(name)
    col.objects.link(obj)
    bpy.context.scene.collection.children.link(col)
    return col


def test_asset_catalog_mark_clear_fake_user_and_override_lifecycle_e2e(tmp_path):
    """Verify catalog UUID reuse, read-only guards, fake_user preservation, and full override lifecycle."""
    lib_dir = tmp_path / "asset_lib"
    lib_dir.mkdir()
    src_blend = lib_dir / "source_prop.blend"

    bpy.ops.wm.read_factory_settings(use_empty=True)
    cat_uuid = str(uuid.uuid4())
    cat_res = ab_ops.upsert_asset_catalog(
        catalog_path="Props/Test",
        catalog_uuid=cat_uuid,
        simple_name="Test Props",
        library_path=str(lib_dir),
    )
    assert cat_res["success"], cat_res

    # Updating existing catalog without catalog_uuid preserves the existing UUID
    cat_update = ab_ops.upsert_asset_catalog(
        catalog_path="Props/Test",
        simple_name="Updated Props",
        library_path=str(lib_dir),
    )
    assert cat_update["success"], cat_update
    assert cat_update["context"]["catalog"]["uuid"] == cat_uuid

    # Cross-matching UUID and path across two distinct catalogs fails closed without deleting either
    second_uuid = str(uuid.uuid4())
    assert ab_ops.upsert_asset_catalog("Props/Other", catalog_uuid=second_uuid, library_path=str(lib_dir))["success"]
    conflict_cat = ab_ops.upsert_asset_catalog("Props/Other", catalog_uuid=cat_uuid, library_path=str(lib_dir))
    assert conflict_cat["success"] is False
    listed_after = ab_ops.list_asset_catalogs(library_path=str(lib_dir))["context"]["catalogs"]
    assert len(listed_after) == 2

    # FOLLOW_PREFS is rejected before creating a dirty library entry
    lib_count_before = len(bpy.context.preferences.filepaths.asset_libraries)
    bad_lib = ab_ops.configure_asset_library(name="InvalidMethodLib", path=str(lib_dir), import_method="FOLLOW_PREFS")
    assert bad_lib["success"] is False
    assert len(bpy.context.preferences.filepaths.asset_libraries) == lib_count_before

    col = _make_crate_collection("CrateCol")

    # Malformed catalog_id fails before marking the collection
    bad_cat = ab_ops.mark_datablock_asset(data_type="collections", name="CrateCol", catalog_id="not-a-uuid")
    assert bad_cat["success"] is False
    assert col.asset_data is None

    # Missing preview file fails before marking
    bad_preview = ab_ops.mark_datablock_asset(
        data_type="collections",
        name="CrateCol",
        preview_filepath=str(tmp_path / "missing.png"),
    )
    assert bad_preview["success"] is False
    assert col.asset_data is None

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

    # clear_datablock_asset(fake_user=True) must preserve use_fake_user AFTER asset_clear()
    clear_res = ab_ops.clear_datablock_asset(
        data_type="collections",
        name="CrateCol",
        confirm_clear=True,
        fake_user=True,
    )
    assert clear_res["success"], clear_res
    assert clear_res["context"]["fake_user_preserved"] is True
    assert col.use_fake_user is True

    # Re-mark and save source library fixture
    mark_again = ab_ops.mark_datablock_asset(
        data_type="collections",
        name="CrateCol",
        catalog_id=cat_uuid,
    )
    assert mark_again["success"], mark_again
    bpy.ops.wm.save_as_mainfile(filepath=str(src_blend))

    # Fresh scene with a pre-existing SAME-NAME local CrateCol to verify identity disambiguation
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cats = ab_ops.list_asset_catalogs(library_path=str(lib_dir))
    assert cats["success"], cats
    assert any(entry["uuid"] == cat_uuid for entry in cats["context"]["catalogs"])

    local_existing = bpy.data.collections.new("CrateCol")
    bpy.context.scene.collection.children.link(local_existing)

    # create_override=True on local-only collection fails closed without creating an Empty
    obj_count_before = len(bpy.data.objects)
    local_ov_inst = lo_ops.instantiate_linked_collection(collection_name="CrateCol", create_override=True)
    assert local_ov_inst["success"] is False
    assert len(bpy.data.objects) == obj_count_before

    # Invalid target_collection must fail without importing any library
    bad_import = lo_ops.import_library_hierarchy(
        filepath=str(src_blend),
        mode="link",
        data_type="collections",
        names=["CrateCol"],
        link_to_scene=True,
        target_collection="MissingTargetCol",
    )
    assert bad_import["success"] is False
    assert len(bpy.data.libraries) == 0

    # Same-name link + override must resolve the linked CrateCol, NOT the local one
    imported = lo_ops.import_library_hierarchy(
        filepath=str(src_blend),
        mode="link",
        data_type="collections",
        names=["CrateCol"],
        link_to_scene=True,
        create_override=True,
    )
    assert imported["success"], imported
    item = imported["context"]["items"][0]
    assert item["source_library"]["is_linked"] is True
    assert item["source_library"]["library_name"] == "source_prop.blend"
    assert item["local_override"]["is_override"] is True
    assert item["linked_to_scene"] is True

    ov_name = item["local_override"]["local_name"]

    # Attempting to mark an override as asset must fail up front
    mark_ov = ab_ops.mark_datablock_asset(data_type="collections", name=ov_name)
    assert mark_ov["success"] is False

    # Instantiating with create_override=True targets the linked collection even when an override exists
    inst = lo_ops.instantiate_linked_collection(
        collection_name="CrateCol",
        instance_name="CrateInst",
        create_override=True,
    )
    assert inst["success"], inst
    assert inst["context"]["override_created"] is True
    assert inst["context"]["source_library"]["library_name"] == "source_prop.blend"

    # Read-only override target_collection fails before creating an Empty or importing
    obj_count_ro = len(bpy.data.objects)
    assert (
        lo_ops.instantiate_linked_collection(
            collection_name="CrateCol",
            target_collection=ov_name,
        )["success"]
        is False
    )
    assert len(bpy.data.objects) == obj_count_ro
    lib_count_ro = len(bpy.data.libraries)
    assert (
        lo_ops.import_library_hierarchy(
            filepath=str(src_blend),
            mode="link",
            data_type="collections",
            names=["CrateCol"],
            link_to_scene=True,
            target_collection=ov_name,
        )["success"]
        is False
    )
    assert len(bpy.data.libraries) == lib_count_ro

    # Indirect linked mesh where make_local() keeps the ID linked must fail instead of returning fake success
    indirect_meshes = [m for m in bpy.data.meshes if m.library is not None and m.is_library_indirect]
    if indirect_meshes:
        stuck = lo_ops.make_datablock_local("meshes", indirect_meshes[0].name, confirm_make_local=True)
        assert stuck["success"] is False
        assert stuck["context"]["local_override"]["is_local_data"] is False

    # Destructive guards fail closed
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

    # Make local on the override and verify ownership flips to local
    local_res = lo_ops.make_datablock_local(
        "collections",
        ov_name,
        confirm_make_local=True,
    )
    assert local_res["success"], local_res
    assert local_res["context"]["local_override"]["is_local_data"] is True

    # Simulate missing library path and verify unresolved reporting
    for lib in bpy.data.libraries:
        if Path(bpy.path.abspath(lib.filepath)).name == "source_prop.blend":
            lib.filepath = str(tmp_path / "missing_source_prop.blend")
    missing_report = lo_ops.inspect_linked_libraries()
    assert missing_report["success"], missing_report
    assert missing_report["context"]["missing_library_count"] >= 1
    assert missing_report["context"]["unresolved_count"] >= 1
