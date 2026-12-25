"""Offline unit tests for Asset Browser and library override ops using Blender doubles."""

from __future__ import annotations

import os
import sys
import types
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from dcc_mcp_blender import _asset_browser_ops as ab_ops
from dcc_mcp_blender import _library_override_ops as lo_ops


class _FakeTag:
    def __init__(self, name: str):
        self.name = name


class _FakeTags(list):
    def new(self, name: str, skip_if_exists: bool = False):
        if skip_if_exists:
            for item in self:
                if item.name == name:
                    return item
        tag = _FakeTag(name)
        self.append(tag)
        return tag


class _FakeAssetData:
    def __init__(self, include_license_fields: bool = True):
        self.description = ""
        self.author = ""
        self.catalog_id = ""
        self.catalog_simple_name = ""
        self.tags = _FakeTags()
        if include_license_fields:
            self.copyright = ""
            self.license = ""


class _FakePreview:
    def __init__(self, width: int = 128, height: int = 128):
        self.image_size = (width, height)


class _FakeLibrary:
    def __init__(
        self,
        name: str,
        filepath: str,
        *,
        is_relative: bool = False,
        is_missing: bool = False,
        packed_file: Any = None,
        parent: Optional[_FakeLibrary] = None,
    ):
        self.name = name
        self.filepath = filepath
        self.is_relative = is_relative
        self.is_missing = is_missing
        self.packed_file = packed_file
        self.parent = parent


class _FakeOverrideOp:
    def __init__(self, operation: str, subitem_local_name: str = "", subitem_reference_name: str = ""):
        self.operation = operation
        self.flag = 0
        self.subitem_local_name = subitem_local_name
        self.subitem_reference_name = subitem_reference_name


class _FakeOverrideProp:
    def __init__(self, rna_path: str, operations: Optional[List[_FakeOverrideOp]] = None):
        self.rna_path = rna_path
        self.operations = list(operations or [])


class _FakeOverrideLibrary:
    def __init__(
        self,
        reference: Any,
        *,
        is_system_override: bool = False,
        is_resync_needed: bool = False,
        hierarchy_root: Any = None,
        properties: Optional[List[_FakeOverrideProp]] = None,
        legacy_resync: bool = False,
        data_container: Optional[Dict[str, Any]] = None,
        owner: Any = None,
    ):
        self.reference = reference
        self.is_system_override = is_system_override
        self.is_resync_needed = is_resync_needed
        self.hierarchy_root = hierarchy_root
        self.properties = list(properties or [])
        self.calls: List[Any] = []
        self._legacy_resync = legacy_resync
        self._data_container = data_container
        self._owner = owner

        if legacy_resync:
            self.resync = self._resync_legacy
        else:
            self.resync = self._resync_modern

    def _resync_modern(self, scene, view_layer, enforce=False):
        self.calls.append(("resync_modern", scene.name, view_layer.name, enforce))
        self.is_resync_needed = False
        return True

    def _resync_legacy(self, scene, view_layer):
        self.calls.append(("resync_legacy", scene.name, view_layer.name))
        self.is_resync_needed = False
        return True

    def reset(self, do_hierarchy=False):
        self.calls.append(("reset", do_hierarchy))
        self.properties.clear()

    def destroy(self, do_hierarchy=False):
        self.calls.append(("destroy", do_hierarchy))
        if self._data_container is not None and self._owner is not None:
            self._data_container.pop(self._owner.name, None)


class _FakeContainer(dict):
    def __iter__(self):
        return iter(self.values())

    def link(self, item):
        self[item.name] = item


class _FakeCollection:
    def __init__(self, name: str, library: Optional[_FakeLibrary] = None, bpy_data: Any = None):
        self.name = name
        self.library = library
        self.override_library: Optional[_FakeOverrideLibrary] = None
        self.is_library_indirect = False
        self.is_missing = False
        self.is_editable = library is None
        self.asset_data: Optional[_FakeAssetData] = None
        self.preview: Optional[_FakePreview] = None
        self.use_fake_user = False
        self.objects = _FakeContainer()
        self.children = _FakeContainer()
        self._bpy_data = bpy_data
        self._include_license_fields = True

    def asset_mark(self):
        if self.asset_data is None:
            self.asset_data = _FakeAssetData(include_license_fields=self._include_license_fields)

    def asset_clear(self):
        self.asset_data = None

    def asset_generate_preview(self):
        self.preview = _FakePreview(256, 256)

    def override_hierarchy_create(self, scene, view_layer, do_fully_editable=False):
        ov_name = self.name + "_override"
        ov = _FakeCollection(ov_name, library=None, bpy_data=self._bpy_data)
        ov.override_library = _FakeOverrideLibrary(
            self,
            is_system_override=False,
            is_resync_needed=False,
            hierarchy_root=ov,
            data_container=self._bpy_data.collections if self._bpy_data else None,
            owner=ov,
        )
        ov.is_editable = True
        if self._bpy_data is not None:
            self._bpy_data.collections[ov_name] = ov
        return ov

    def override_create(self, remap_local_usages=True):
        ov_name = self.name + "_override"
        ov = _FakeCollection(ov_name, library=None, bpy_data=self._bpy_data)
        ov.override_library = _FakeOverrideLibrary(
            self,
            hierarchy_root=ov,
            data_container=self._bpy_data.collections if self._bpy_data else None,
            owner=ov,
        )
        ov.is_editable = True
        if self._bpy_data is not None:
            self._bpy_data.collections[ov_name] = ov
        return ov

    def make_local(self, clear_proxy=False, clear_liboverride=True, clear_asset_data=False):
        self.library = None
        if clear_liboverride:
            self.override_library = None
        if clear_asset_data:
            self.asset_data = None
        self.is_editable = True
        return self


class _FakeObject:
    def __init__(self, name: str, data: Any = None, library: Optional[_FakeLibrary] = None):
        self.name = name
        self.data = data
        self.library = library
        self.override_library: Optional[_FakeOverrideLibrary] = None
        self.is_library_indirect = False
        self.is_missing = False
        self.is_editable = library is None
        self.instance_type = "NONE"
        self.instance_collection = None
        self.location = (0.0, 0.0, 0.0)
        self.asset_data: Optional[_FakeAssetData] = None
        self.preview: Optional[_FakePreview] = None
        self.use_fake_user = False


class _FakeObjectsContainer(_FakeContainer):
    def new(self, name: str, data: Any):
        obj = _FakeObject(name, data=data)
        self[name] = obj
        return obj


class _FakeAssetLibraryPref:
    def __init__(self, name: str, path: str, include_import_method: bool = True, include_relative: bool = True):
        self.name = name
        self.path = path
        if include_import_method:
            self.import_method = "FOLLOW_PREFS"
        if include_relative:
            self.use_relative_path = False


class _FakeAssetLibraries(list):
    def __init__(self, include_import_method: bool = True, include_relative: bool = True):
        super().__init__()
        self._include_import_method = include_import_method
        self._include_relative = include_relative

    def new(self, name: str, directory: str):
        item = _FakeAssetLibraryPref(
            name,
            directory,
            include_import_method=self._include_import_method,
            include_relative=self._include_relative,
        )
        self.append(item)
        return item


class _FakeLoadContext:
    def __init__(self, data: Any, filepath: str, link: bool):
        self._data = data
        self._filepath = filepath
        self._link = link
        self.data_from = types.SimpleNamespace(
            collections=["RemoteChair"],
            objects=[],
            materials=[],
            meshes=[],
            lights=[],
            cameras=[],
            worlds=[],
            node_groups=[],
            actions=[],
            armatures=[],
        )
        self.data_to = types.SimpleNamespace(collections=[])

    def __enter__(self):
        return self.data_from, self.data_to

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            return False
        lib = _FakeLibrary(Path(self._filepath).name, self._filepath) if self._link else None
        if lib is not None:
            self._data.libraries.append(lib)
        loaded = []
        for item_name in self.data_to.collections:
            col = _FakeCollection(item_name, library=lib, bpy_data=self._data)
            self._data.collections[item_name] = col
            loaded.append(col)
        self.data_to.collections = loaded
        return False


def _make_fake_bpy(
    tmp_path: Path,
    *,
    version=(4, 2, 0),
    include_import_method: bool = True,
    include_relative: bool = True,
    include_license_fields: bool = True,
):
    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(version=version)

    scene_col = _FakeCollection("Scene Collection")
    view_layer = types.SimpleNamespace(name="ViewLayer")
    scene = types.SimpleNamespace(name="Scene", collection=scene_col, view_layers=[view_layer])

    data = types.SimpleNamespace(
        filepath=str(tmp_path / "shot.blend"),
        libraries=[],
        collections=_FakeContainer(),
        objects=_FakeObjectsContainer(),
        materials=_FakeContainer(),
        meshes=_FakeContainer(),
        lights=_FakeContainer(),
        cameras=_FakeContainer(),
        worlds=_FakeContainer(),
        node_groups=_FakeContainer(),
        actions=_FakeContainer(),
        armatures=_FakeContainer(),
        scenes=_FakeContainer({"Scene": scene}),
    )
    data.libraries_load_calls = []

    def _load(filepath, link=False):
        data.libraries_load_calls.append((filepath, link))
        return _FakeLoadContext(data, filepath, link)

    data.libraries = _LibrariesList(_load)
    bpy.data = data

    asset_libs = _FakeAssetLibraries(
        include_import_method=include_import_method,
        include_relative=include_relative,
    )
    prefs = types.SimpleNamespace(filepaths=types.SimpleNamespace(asset_libraries=asset_libs))
    saved_prefs = []
    bpy.context = types.SimpleNamespace(
        preferences=prefs,
        scene=scene,
        view_layer=view_layer,
    )

    def _abspath(raw: str) -> str:
        if raw.startswith("//"):
            return os.path.normpath(str(Path(data.filepath).parent / raw[2:]))
        return os.path.normpath(raw)

    bpy.path = types.SimpleNamespace(abspath=_abspath)
    bpy.ops = types.SimpleNamespace(
        wm=types.SimpleNamespace(save_userpref=lambda: saved_prefs.append(True)),
        ed=types.SimpleNamespace(
            lib_id_load_custom_preview=lambda *args, **kwargs: saved_prefs.append(("preview", kwargs))
        ),
    )
    bpy._saved_prefs = saved_prefs
    bpy._include_license_fields = include_license_fields
    return bpy


class _LibrariesList(list):
    def __init__(self, load_fn):
        super().__init__()
        self._load_fn = load_fn

    def load(self, filepath, link=False):
        return self._load_fn(filepath, link=link)


def _install_bpy(monkeypatch, bpy_mod):
    monkeypatch.setitem(sys.modules, "bpy", bpy_mod)


def test_asset_library_and_catalog_metadata_roundtrip(monkeypatch, tmp_path):
    lib_dir = tmp_path / "studio_assets"
    lib_dir.mkdir()
    bpy = _make_fake_bpy(tmp_path, version=(4, 2, 0))
    _install_bpy(monkeypatch, bpy)

    cfg = ab_ops.configure_asset_library(
        name="Studio",
        path=str(lib_dir),
        import_method="LINK",
        use_relative_path=True,
    )
    assert cfg["success"] is True
    assert cfg["context"]["created"] is True
    assert cfg["context"]["library"]["import_method"] == "LINK"
    assert cfg["context"]["library"]["use_relative_path"] is True

    cat_uuid = str(uuid.uuid4())
    upsert = ab_ops.upsert_asset_catalog(
        catalog_path="Props/Furniture/Chairs",
        catalog_uuid=cat_uuid,
        simple_name="Chairs",
        library_name="Studio",
    )
    assert upsert["success"] is True
    assert upsert["context"]["created"] is True

    # Write a malformed line to verify read-only warning reporting
    cats_file = lib_dir / "blender_assets.cats.txt"
    with cats_file.open("a", encoding="utf-8") as handle:
        handle.write("bad-entry-without-colon\n")

    listed_cats = ab_ops.list_asset_catalogs(library_name="Studio")
    assert listed_cats["success"] is True
    assert listed_cats["context"]["count"] == 1
    assert listed_cats["context"]["catalogs"][0]["uuid"] == cat_uuid
    assert listed_cats["context"]["catalogs"][0]["path"] == "Props/Furniture/Chairs"
    assert len(listed_cats["context"]["warnings"]) == 1

    # Updating the same catalog path keeps the file clean and updates the entry
    updated = ab_ops.upsert_asset_catalog(
        catalog_path="Props/Furniture/Chairs",
        catalog_uuid=cat_uuid,
        simple_name="Hero Chairs",
        library_name="Studio",
    )
    assert updated["success"] is True
    assert updated["context"]["created"] is False

    libs = ab_ops.list_asset_libraries()
    assert libs["success"] is True
    assert libs["context"]["count"] == 1
    assert libs["context"]["libraries"][0]["catalog_count"] == 1
    assert libs["context"]["libraries"][0]["catalog_file_exists"] is True


def test_mark_update_inspect_list_and_fail_closed_clear_asset(monkeypatch, tmp_path):
    bpy = _make_fake_bpy(tmp_path, version=(4, 2, 0))
    _install_bpy(monkeypatch, bpy)

    chair = _FakeCollection("HeroChair", library=None, bpy_data=bpy.data)
    bpy.data.collections["HeroChair"] = chair

    cat_uuid = str(uuid.uuid4())
    marked = ab_ops.mark_datablock_asset(
        data_type="collections",
        name="HeroChair",
        description="Oak dining chair",
        author="Pipeline",
        copyright_text="CC0",
        license_text="MIT",
        catalog_id=cat_uuid,
        catalog_simple_name="Chairs",
        tags=["furniture", "hero"],
        generate_preview=True,
    )
    assert marked["success"] is True
    assert marked["context"]["source_library"]["is_linked"] is False
    assert marked["context"]["local_override"]["local_name"] == "HeroChair"
    assert marked["context"]["local_override"]["is_local_data"] is True
    assert marked["context"]["asset"]["is_asset"] is True
    assert marked["context"]["asset"]["tags"] == ["furniture", "hero"]
    assert marked["context"]["asset"]["has_preview"] is True

    updated = ab_ops.update_datablock_asset_metadata(
        data_type="collections",
        name="HeroChair",
        add_tags=["dining"],
        remove_tags=["hero"],
    )
    assert updated["success"] is True
    assert updated["context"]["asset"]["tags"] == ["furniture", "dining"]

    listed = ab_ops.list_marked_assets(catalog_id=cat_uuid, tag="dining")
    assert listed["success"] is True
    assert listed["context"]["count"] == 1
    assert listed["context"]["assets"][0]["local_override"]["local_name"] == "HeroChair"

    # Fail-closed guard rejects missing and non-boolean confirmation
    refused_default = ab_ops.clear_datablock_asset(data_type="collections", name="HeroChair")
    assert refused_default["success"] is False
    refused_str = ab_ops.clear_datablock_asset(data_type="collections", name="HeroChair", confirm_clear="true")
    assert refused_str["success"] is False
    assert chair.asset_data is not None

    cleared = ab_ops.clear_datablock_asset(
        data_type="collections",
        name="HeroChair",
        confirm_clear=True,
        fake_user=True,
    )
    assert cleared["success"] is True
    assert cleared["context"]["asset"]["is_asset"] is False
    assert cleared["context"]["fake_user_preserved"] is True


def test_version_aware_checks_for_older_blender_api(monkeypatch, tmp_path):
    lib_dir = tmp_path / "legacy_lib"
    lib_dir.mkdir()
    bpy = _make_fake_bpy(
        tmp_path,
        version=(3, 6, 0),
        include_import_method=False,
        include_relative=False,
        include_license_fields=False,
    )
    _install_bpy(monkeypatch, bpy)

    cfg = ab_ops.configure_asset_library(
        name="Legacy",
        path=str(lib_dir),
        import_method="LINK",
        use_relative_path=True,
    )
    assert cfg["success"] is True
    assert len(cfg["context"]["warnings"]) == 2

    col = _FakeCollection("LegacyAsset", bpy_data=bpy.data)
    col._include_license_fields = False
    bpy.data.collections["LegacyAsset"] = col

    res = ab_ops.mark_datablock_asset(
        data_type="collections",
        name="LegacyAsset",
        copyright_text="Example",
    )
    assert res["success"] is False
    assert "3.6.0" in res["error"]

    # Legacy override resync without `enforce` parameter
    src_file = tmp_path / "props.blend"
    src_file.write_bytes(b"BLENDER")
    lib = _FakeLibrary("props.blend", str(src_file))
    bpy.data.libraries.append(lib)
    ref_col = _FakeCollection("Crate", library=lib, bpy_data=bpy.data)
    ov_col = _FakeCollection("Crate_ov", library=None, bpy_data=bpy.data)
    ov_col.override_library = _FakeOverrideLibrary(
        ref_col,
        is_resync_needed=True,
        legacy_resync=True,
        data_container=bpy.data.collections,
        owner=ov_col,
    )
    bpy.data.collections["Crate_ov"] = ov_col

    resynced = lo_ops.resync_library_override(data_type="collections", name="Crate_ov")
    assert resynced["success"] is True
    assert ov_col.override_library.calls[0][0] == "resync_legacy"


def test_linked_collection_override_missing_library_and_identity_separation(monkeypatch, tmp_path):
    bpy = _make_fake_bpy(tmp_path, version=(4, 2, 0))
    _install_bpy(monkeypatch, bpy)

    existing_blend = tmp_path / "props.blend"
    existing_blend.write_bytes(b"BLENDER")
    nested_parent = _FakeLibrary("master.blend", str(existing_blend))
    props_lib = _FakeLibrary("props.blend", "//props.blend", is_relative=True, parent=nested_parent)
    missing_lib = _FakeLibrary("missing_char.blend", str(tmp_path / "does_not_exist.blend"))
    bpy.data.libraries.extend([props_lib, missing_lib])

    linked_col = _FakeCollection("PropBarrel", library=props_lib, bpy_data=bpy.data)
    linked_col.is_library_indirect = True
    missing_col = _FakeCollection("MissingRig", library=missing_lib, bpy_data=bpy.data)
    missing_col.is_missing = True

    ref_col = _FakeCollection("PropHero", library=props_lib, bpy_data=bpy.data)
    ov_col = _FakeCollection("PropHero_local_override", library=None, bpy_data=bpy.data)
    ov_col.override_library = _FakeOverrideLibrary(
        ref_col,
        is_system_override=False,
        is_resync_needed=True,
        hierarchy_root=ov_col,
        properties=[_FakeOverrideProp("objects", [_FakeOverrideOp("INSERT_AFTER", "ExtraObj", "")])],
        data_container=bpy.data.collections,
        owner=ov_col,
    )

    bpy.data.collections["PropBarrel"] = linked_col
    bpy.data.collections["MissingRig"] = missing_col
    bpy.data.collections["PropHero_local_override"] = ov_col

    # Cannot mark pure linked collection as asset
    mark_linked = ab_ops.mark_datablock_asset(data_type="collections", name="PropBarrel")
    assert mark_linked["success"] is False
    assert mark_linked["context"]["source_library"]["library_name"] == "props.blend"
    assert mark_linked["context"]["local_override"]["editability_status"] == "linked_read_only"

    # Library inspection reports nested parent, indirect counts, and missing library
    lib_report = lo_ops.inspect_linked_libraries()
    assert lib_report["success"] is True
    assert lib_report["context"]["count"] == 2
    assert lib_report["context"]["missing_library_count"] == 1
    assert lib_report["context"]["unresolved_count"] == 1
    props_entry = [entry for entry in lib_report["context"]["libraries"] if entry["name"] == "props.blend"][0]
    assert props_entry["parent_library"] == "master.blend"
    assert props_entry["is_indirect_library"] is True
    assert props_entry["usage"]["indirect_count"] == 1
    assert props_entry["usage"]["override_count"] == 1

    # Override inspection strictly separates source_library and local_override
    ov_report = lo_ops.inspect_library_overrides(data_type="collections", name="PropHero_local_override")
    assert ov_report["success"] is True
    item = ov_report["context"]["items"][0]
    assert item["source_library"]["library_name"] == "props.blend"
    assert item["source_library"]["reference_name"] == "PropHero"
    assert item["local_override"]["local_name"] == "PropHero_local_override"
    assert item["local_override"]["is_override"] is True
    assert item["local_override"]["resync_needed"] is True
    assert item["local_override"]["editability_status"] == "override_editable"
    assert item["override_property_count"] == 1

    # Creating an override on a missing library fails closed
    bad_ov = lo_ops.create_library_override(data_type="collections", name="MissingRig")
    assert bad_ov["success"] is False

    # Creating an override on a linked collection succeeds with separate identities
    created = lo_ops.create_library_override(data_type="collections", name="PropBarrel")
    assert created["success"] is True
    assert created["context"]["source_library"]["reference_name"] == "PropBarrel"
    assert created["context"]["local_override"]["local_name"] == "PropBarrel_override"
    assert created["context"]["local_override"]["is_override"] is True
    assert created["context"]["used_api"] == "override_hierarchy_create"


def test_destructive_override_operations_fail_closed_and_succeed_explicitly(monkeypatch, tmp_path):
    bpy = _make_fake_bpy(tmp_path, version=(4, 2, 0))
    _install_bpy(monkeypatch, bpy)

    src_blend = tmp_path / "env.blend"
    src_blend.write_bytes(b"BLENDER")
    lib = _FakeLibrary("env.blend", str(src_blend))
    bpy.data.libraries.append(lib)

    ref_col = _FakeCollection("Tree", library=lib, bpy_data=bpy.data)
    ov_col = _FakeCollection("Tree_ov", library=None, bpy_data=bpy.data)
    ov_col.override_library = _FakeOverrideLibrary(
        ref_col,
        is_resync_needed=True,
        properties=[_FakeOverrideProp("location")],
        data_container=bpy.data.collections,
        owner=ov_col,
    )
    bpy.data.collections["Tree_ov"] = ov_col

    # enforce=True resync requires confirm_enforce=True
    assert lo_ops.resync_library_override("collections", "Tree_ov", enforce=True)["success"] is False
    assert (
        lo_ops.resync_library_override("collections", "Tree_ov", enforce=True, confirm_enforce=True)["success"] is True
    )

    # reset / clear / make_local all refuse without strict boolean True
    assert lo_ops.reset_library_override("collections", "Tree_ov")["success"] is False
    assert lo_ops.reset_library_override("collections", "Tree_ov", confirm_reset="true")["success"] is False
    assert lo_ops.clear_library_override("collections", "Tree_ov")["success"] is False
    assert lo_ops.make_datablock_local("collections", "Tree_ov")["success"] is False

    # Reset succeeds explicitly
    reset_res = lo_ops.reset_library_override("collections", "Tree_ov", confirm_reset=True, reset_hierarchy=True)
    assert reset_res["success"] is True
    assert ov_col.override_library.properties == []

    # Make local succeeds explicitly and keeps previous source_library separate from local result
    local_res = lo_ops.make_datablock_local("collections", "Tree_ov", confirm_make_local=True)
    assert local_res["success"] is True
    assert local_res["context"]["source_library"]["library_name"] == "env.blend"
    assert local_res["context"]["local_override"]["is_local_data"] is True
    assert local_res["context"]["local_override"]["is_override"] is False
    assert local_res["context"]["local_override"]["editability_status"] == "local"

    # Re-create an override to test clear_library_override
    ov2 = _FakeCollection("Tree_ov2", library=None, bpy_data=bpy.data)
    ov2.override_library = _FakeOverrideLibrary(
        ref_col,
        data_container=bpy.data.collections,
        owner=ov2,
    )
    bpy.data.collections["Tree_ov2"] = ov2
    cleared = lo_ops.clear_library_override("collections", "Tree_ov2", confirm_clear=True)
    assert cleared["success"] is True
    assert cleared["context"]["source_library"]["library_name"] == "env.blend"
    assert cleared["context"]["local_override"]["editability_status"] == "cleared"


def test_instantiate_and_import_library_hierarchy_ownership_readback(monkeypatch, tmp_path):
    bpy = _make_fake_bpy(tmp_path, version=(4, 2, 0))
    _install_bpy(monkeypatch, bpy)

    src_blend = tmp_path / "assets.blend"
    src_blend.write_bytes(b"BLENDER")

    imported = lo_ops.import_library_hierarchy(
        filepath=str(src_blend),
        mode="link",
        data_type="collections",
        names=["RemoteChair"],
        link_to_scene=True,
        create_override=True,
    )
    assert imported["success"] is True
    assert imported["context"]["count"] == 1
    item = imported["context"]["items"][0]
    assert item["source_library"]["library_name"] == "assets.blend"
    assert item["source_library"]["reference_name"] == "RemoteChair"
    assert item["local_override"]["local_name"] == "RemoteChair_override"
    assert item["local_override"]["is_override"] is True
    assert item["linked_to_scene"] is True

    inst = lo_ops.instantiate_linked_collection(
        collection_name="RemoteChair",
        instance_name="ChairInstance_01",
        location=[1.0, 2.0, 0.0],
        create_override=True,
    )
    assert inst["success"] is True
    assert inst["context"]["instance_object"]["local_name"] == "ChairInstance_01"
    assert inst["context"]["source_library"]["library_name"] == "assets.blend"
    assert inst["context"]["local_override"]["is_override"] is True
    assert inst["context"]["override_created"] is True
