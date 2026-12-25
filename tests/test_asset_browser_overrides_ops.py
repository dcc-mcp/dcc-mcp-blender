"""Offline unit tests for Asset Browser and library override ops using Blender doubles.

The doubles intentionally mirror real Blender quirks that affect asset/override
safety: read-only ``catalog_simple_name``, ``asset_clear()`` resetting
``use_fake_user``, and ``bpy.data`` containers holding same-name local and
linked data-blocks where ``.get(name)`` prefers the local block.
"""

from __future__ import annotations

import os
import sys
import types
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from dcc_mcp_blender import _asset_browser_ops as ab_ops
from dcc_mcp_blender import _datablock_identity as identity_mod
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


class _FakeEnumItem:
    def __init__(self, identifier: str):
        self.identifier = identifier


class _FakePropertyMeta:
    def __init__(self, enum_items: Optional[List[str]] = None, is_readonly: bool = False):
        self.enum_items = [_FakeEnumItem(item) for item in enum_items] if enum_items is not None else None
        self.is_readonly = is_readonly


class _FakeAssetData:
    def __init__(self, include_license_fields: bool = True, ignore_invalid_catalog_id: bool = False):
        self.description = ""
        self.author = ""
        self._catalog_id = "00000000-0000-0000-0000-000000000000"
        self._catalog_simple_name = ""
        self._ignore_invalid_catalog_id = ignore_invalid_catalog_id
        self.tags = _FakeTags()
        if include_license_fields:
            self.copyright = ""
            self.license = ""

    @property
    def catalog_id(self) -> str:
        return self._catalog_id

    @catalog_id.setter
    def catalog_id(self, value: str) -> None:
        if value == "":
            self._catalog_id = "00000000-0000-0000-0000-000000000000"
            return
        try:
            parsed = uuid.UUID(str(value))
        except ValueError:
            # Mirror Blender silently ignoring malformed catalog_id values.
            return
        if self._ignore_invalid_catalog_id and str(value) != str(parsed):
            return
        self._catalog_id = str(parsed)

    @property
    def catalog_simple_name(self) -> str:
        # Matches real Blender AssetMetaData.catalog_simple_name (is_readonly=True).
        return self._catalog_simple_name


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
        data_container: Optional[_FakeContainer] = None,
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

    def _resync_modern(self, scene, view_layer=None, enforce=False):
        self.calls.append(("resync_modern", scene.name, view_layer.name if view_layer else None, enforce))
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
            self._data_container.remove(self._owner)


class _FakeContainer:
    """List-backed container supporting same-name local and linked IDs like real Blender."""

    def __init__(self, initial: Optional[Dict[str, Any]] = None):
        self._items: List[Any] = list((initial or {}).values())

    def __iter__(self):
        return iter(list(self._items))

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, key: Any) -> bool:
        if isinstance(key, str):
            return any(getattr(item, "name", None) == key for item in self._items)
        return key in self._items

    def __setitem__(self, name: str, item: Any) -> None:
        item.name = name
        self._items.append(item)

    def get(self, name: str, default: Any = None) -> Any:
        # Mirror Blender's preference for local IDs over same-name linked IDs.
        linked_match = None
        for item in self._items:
            if getattr(item, "name", None) == name:
                if getattr(item, "library", None) is None:
                    return item
                if linked_match is None:
                    linked_match = item
        return linked_match if linked_match is not None else default

    def link(self, item: Any) -> None:
        if item not in self._items:
            self._items.append(item)

    def remove(self, item: Any) -> None:
        if item in self._items:
            self._items.remove(item)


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
        if self.override_library is not None:
            # Blender silently ignores asset_mark() on library overrides.
            return
        if self.asset_data is None:
            self.asset_data = _FakeAssetData(include_license_fields=self._include_license_fields)

    def asset_clear(self):
        self.asset_data = None
        # Real Blender ID.asset_clear() resets use_fake_user to False.
        self.use_fake_user = False

    def asset_generate_preview(self):
        self.preview = _FakePreview(256, 256)

    def override_hierarchy_create(self, scene, view_layer, do_fully_editable=False):
        # Real Blender keeps the same .name as the linked reference.
        ov = _FakeCollection(self.name, library=None, bpy_data=self._bpy_data)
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
            self._bpy_data.collections.link(ov)
        return ov

    def override_create(self, remap_local_usages=True):
        ov = _FakeCollection(self.name, library=None, bpy_data=self._bpy_data)
        ov.override_library = _FakeOverrideLibrary(
            self,
            hierarchy_root=ov,
            data_container=self._bpy_data.collections if self._bpy_data else None,
            owner=ov,
        )
        ov.is_editable = True
        if self._bpy_data is not None:
            self._bpy_data.collections.link(ov)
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
        self.link(obj)
        return obj


class _FakeAssetLibraryPref:
    def __init__(self, name: str, path: str, include_import_method: bool = True, include_relative: bool = True):
        self.name = name
        self.path = path
        if include_import_method:
            self.import_method = "LINK"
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
            collections=["RemoteChair", "CrateCol"],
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
            self._data.collections.link(col)
            loaded.append(col)
        self.data_to.collections = loaded
        return False


class _LibrariesList(list):
    def __init__(self, load_fn):
        super().__init__()
        self._load_fn = load_fn

    def load(self, filepath, link=False):
        return self._load_fn(filepath, link=link)


class _LazyEdOps:
    """Mimics Blender's bpy.ops.ed where getattr always returns a wrapper, even unregistered."""

    def __init__(self, registered: Optional[List[str]] = None):
        self._registered = list(registered or [])

    def __dir__(self) -> List[str]:
        return list(self._registered)

    def __getattr__(self, name: str):
        def _missing(*args, **kwargs):
            raise AttributeError("Operator {} is not registered".format(name))

        return _missing


def _make_fake_bpy(
    tmp_path: Path,
    *,
    version=(4, 2, 0),
    include_import_method: bool = True,
    import_method_enum_items: Optional[List[str]] = None,
    include_relative: bool = True,
    include_license_fields: bool = True,
    ed_ops: Any = None,
):
    bpy = types.ModuleType("bpy")
    bpy.app = types.SimpleNamespace(version=version)
    user_lib_props = {}
    if include_import_method:
        enum_vals = (
            list(import_method_enum_items)
            if import_method_enum_items is not None
            else ["LINK", "APPEND", "APPEND_REUSE", "PACK"]
        )
        user_lib_props["import_method"] = _FakePropertyMeta(enum_items=enum_vals)
    bpy.types = types.SimpleNamespace(
        UserAssetLibrary=types.SimpleNamespace(bl_rna=types.SimpleNamespace(properties=user_lib_props))
    )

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
    resolved_ed = (
        ed_ops
        if ed_ops is not None
        else types.SimpleNamespace(
            lib_id_load_custom_preview=lambda *args, **kwargs: saved_prefs.append(("preview", kwargs))
        )
    )
    bpy.ops = types.SimpleNamespace(
        wm=types.SimpleNamespace(save_userpref=lambda: saved_prefs.append(True)),
        ed=resolved_ed,
    )
    bpy._saved_prefs = saved_prefs
    bpy._include_license_fields = include_license_fields
    return bpy


def _install_bpy(monkeypatch, bpy_mod):
    monkeypatch.setitem(sys.modules, "bpy", bpy_mod)


def test_asset_library_and_catalog_metadata_roundtrip_preserves_uuid(monkeypatch, tmp_path):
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

    # Updating the same catalog path WITHOUT catalog_uuid must preserve existing UUID
    updated = ab_ops.upsert_asset_catalog(
        catalog_path="Props/Furniture/Chairs",
        simple_name="Hero Chairs",
        library_name="Studio",
    )
    assert updated["success"] is True
    assert updated["context"]["created"] is False
    assert updated["context"]["catalog"]["uuid"] == cat_uuid
    assert updated["context"]["catalog"]["simple_name"] == "Hero Chairs"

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

    # Missing preview_filepath must fail BEFORE marking the data-block
    bad_preview = ab_ops.mark_datablock_asset(
        data_type="collections",
        name="HeroChair",
        preview_filepath=str(tmp_path / "missing_preview.png"),
    )
    assert bad_preview["success"] is False
    assert chair.asset_data is None

    cat_uuid = str(uuid.uuid4())
    marked = ab_ops.mark_datablock_asset(
        data_type="collections",
        name="HeroChair",
        description="Oak dining chair",
        author="Pipeline",
        copyright_text="CC0",
        license_text="MIT",
        catalog_id=cat_uuid,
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

    # clear_datablock_asset(fake_user=True) must preserve use_fake_user AFTER asset_clear()
    cleared = ab_ops.clear_datablock_asset(
        data_type="collections",
        name="HeroChair",
        confirm_clear=True,
        fake_user=True,
    )
    assert cleared["success"] is True
    assert cleared["context"]["asset"]["is_asset"] is False
    assert cleared["context"]["fake_user_preserved"] is True
    assert chair.use_fake_user is True


def test_version_aware_checks_and_preview_operator_dir_detection(monkeypatch, tmp_path):
    lib_dir = tmp_path / "legacy_lib"
    lib_dir.mkdir()
    lazy_ed = _LazyEdOps(registered=[])
    bpy = _make_fake_bpy(
        tmp_path,
        version=(3, 6, 0),
        include_import_method=False,
        include_relative=False,
        include_license_fields=False,
        ed_ops=lazy_ed,
    )
    _install_bpy(monkeypatch, bpy)

    caps = identity_mod.detect_api_capabilities(bpy)
    assert caps["custom_preview_operator_available"] is False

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
    assert col.asset_data is None  # rolled back when post-mark validation fails

    # Legacy override resync without `enforce` parameter
    src_file = tmp_path / "props.blend"
    src_file.write_bytes(b"BLENDER")
    lib = _FakeLibrary("props.blend", str(src_file))
    bpy.data.libraries.append(lib)
    ref_col = _FakeCollection("Crate", library=lib, bpy_data=bpy.data)
    ov_col = _FakeCollection("Crate", library=None, bpy_data=bpy.data)
    ov_col.override_library = _FakeOverrideLibrary(
        ref_col,
        is_resync_needed=True,
        legacy_resync=True,
        data_container=bpy.data.collections,
        owner=ov_col,
    )
    bpy.data.collections.link(ov_col)

    resynced = lo_ops.resync_library_override(data_type="collections", name="Crate")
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
    ov_col = _FakeCollection("PropHero", library=None, bpy_data=bpy.data)
    ov_col.override_library = _FakeOverrideLibrary(
        ref_col,
        is_system_override=False,
        is_resync_needed=True,
        hierarchy_root=ov_col,
        properties=[_FakeOverrideProp("objects", [_FakeOverrideOp("INSERT_AFTER", "ExtraObj", "")])],
        data_container=bpy.data.collections,
        owner=ov_col,
    )

    bpy.data.collections.link(linked_col)
    bpy.data.collections.link(missing_col)
    bpy.data.collections.link(ref_col)
    bpy.data.collections.link(ov_col)

    # Cannot mark pure linked collection OR library override as asset
    mark_linked = ab_ops.mark_datablock_asset(data_type="collections", name="PropBarrel")
    assert mark_linked["success"] is False
    assert mark_linked["context"]["source_library"]["library_name"] == "props.blend"
    assert mark_linked["context"]["local_override"]["editability_status"] == "linked_read_only"

    mark_override = ab_ops.mark_datablock_asset(data_type="collections", name="PropHero")
    assert mark_override["success"] is False
    assert "override" in mark_override["error"].lower()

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
    ov_report = lo_ops.inspect_library_overrides(data_type="collections", name="PropHero")
    assert ov_report["success"] is True
    item = ov_report["context"]["items"][0]
    assert item["source_library"]["library_name"] == "props.blend"
    assert item["source_library"]["reference_name"] == "PropHero"
    assert item["local_override"]["local_name"] == "PropHero"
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
    assert created["context"]["local_override"]["local_name"] == "PropBarrel"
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
    ov_col = _FakeCollection("Tree", library=None, bpy_data=bpy.data)
    ov_col.override_library = _FakeOverrideLibrary(
        ref_col,
        is_resync_needed=True,
        properties=[_FakeOverrideProp("location")],
        data_container=bpy.data.collections,
        owner=ov_col,
    )
    bpy.data.collections.link(ov_col)

    # enforce=True resync requires confirm_enforce=True
    assert lo_ops.resync_library_override("collections", "Tree", enforce=True)["success"] is False
    assert lo_ops.resync_library_override("collections", "Tree", enforce=True, confirm_enforce=True)["success"] is True

    # reset / clear / make_local all refuse without strict boolean True
    assert lo_ops.reset_library_override("collections", "Tree")["success"] is False
    assert lo_ops.reset_library_override("collections", "Tree", confirm_reset="true")["success"] is False
    assert lo_ops.clear_library_override("collections", "Tree")["success"] is False
    assert lo_ops.make_datablock_local("collections", "Tree")["success"] is False

    # Reset succeeds explicitly
    reset_res = lo_ops.reset_library_override("collections", "Tree", confirm_reset=True, reset_hierarchy=True)
    assert reset_res["success"] is True
    assert ov_col.override_library.properties == []

    # Make local succeeds explicitly and keeps previous source_library separate from local result
    local_res = lo_ops.make_datablock_local("collections", "Tree", confirm_make_local=True)
    assert local_res["success"] is True
    assert local_res["context"]["source_library"]["library_name"] == "env.blend"
    assert local_res["context"]["local_override"]["is_local_data"] is True
    assert local_res["context"]["local_override"]["is_override"] is False
    assert local_res["context"]["local_override"]["editability_status"] == "local"

    # Re-create an override to test clear_library_override
    ov2 = _FakeCollection("Tree2", library=None, bpy_data=bpy.data)
    ov2.override_library = _FakeOverrideLibrary(
        ref_col,
        data_container=bpy.data.collections,
        owner=ov2,
    )
    bpy.data.collections.link(ov2)
    cleared = lo_ops.clear_library_override("collections", "Tree2", confirm_clear=True)
    assert cleared["success"] is True
    assert cleared["context"]["source_library"]["library_name"] == "env.blend"
    assert cleared["context"]["local_override"]["editability_status"] == "cleared"


def test_same_name_collision_and_import_preflight_validation(monkeypatch, tmp_path):
    bpy = _make_fake_bpy(tmp_path, version=(4, 2, 0))
    _install_bpy(monkeypatch, bpy)

    src_blend = tmp_path / "assets.blend"
    src_blend.write_bytes(b"BLENDER")

    # Pre-existing local collection with the exact same name as the remote linked collection
    local_col = _FakeCollection("CrateCol", library=None, bpy_data=bpy.data)
    bpy.data.collections.link(local_col)

    # Invalid target_collection must fail BEFORE importing anything
    bad_target = lo_ops.import_library_hierarchy(
        filepath=str(src_blend),
        mode="link",
        data_type="collections",
        names=["CrateCol"],
        link_to_scene=True,
        target_collection="DoesNotExist",
    )
    assert bad_target["success"] is False
    assert len(bpy.data.libraries) == 0
    assert len(bpy.data.libraries_load_calls) == 0

    # Linking a same-name collection must resolve the newly linked ID, NOT the local CrateCol
    imported = lo_ops.import_library_hierarchy(
        filepath=str(src_blend),
        mode="link",
        data_type="collections",
        names=["CrateCol"],
        link_to_scene=True,
        create_override=True,
    )
    assert imported["success"] is True
    assert imported["context"]["count"] == 1
    item = imported["context"]["items"][0]
    assert item["source_library"]["is_linked"] is True
    assert item["source_library"]["library_name"] == "assets.blend"
    assert item["source_library"]["reference_name"] == "CrateCol"
    assert item["local_override"]["local_name"] == "CrateCol"
    assert item["local_override"]["is_override"] is True
    assert item["linked_to_scene"] is True

    # Instantiating with create_override=True must target the linked CrateCol, not the override
    inst = lo_ops.instantiate_linked_collection(
        collection_name="CrateCol",
        instance_name="CrateInstance_01",
        location=[1.0, 2.0, 0.0],
        create_override=True,
    )
    assert inst["success"] is True
    assert inst["context"]["instance_object"]["local_name"] == "CrateInstance_01"
    assert inst["context"]["source_library"]["library_name"] == "assets.blend"
    assert inst["context"]["local_override"]["is_override"] is True
    assert inst["context"]["override_created"] is True


def test_catalog_conflict_import_method_enum_and_invalid_catalog_id(monkeypatch, tmp_path):
    lib_dir = tmp_path / "conflict_lib"
    lib_dir.mkdir()
    bpy = _make_fake_bpy(
        tmp_path,
        version=(4, 5, 13),
        import_method_enum_items=["LINK", "APPEND", "APPEND_REUSE"],
    )
    _install_bpy(monkeypatch, bpy)

    # FOLLOW_PREFS is invalid and must NOT create a dirty asset library entry
    bad_method = ab_ops.configure_asset_library(
        name="BadFollowPrefs",
        path=str(lib_dir),
        import_method="FOLLOW_PREFS",
    )
    assert bad_method["success"] is False
    assert len(bpy.context.preferences.filepaths.asset_libraries) == 0

    # PACK is unsupported on simulated Blender 4.5 and must fail before libraries.new()
    bad_pack = ab_ops.configure_asset_library(
        name="BadPack",
        path=str(lib_dir),
        import_method="PACK",
    )
    assert bad_pack["success"] is False
    assert len(bpy.context.preferences.filepaths.asset_libraries) == 0

    # Cross-matching catalog_uuid and catalog_path across two entries must fail closed
    u1 = str(uuid.uuid4())
    u2 = str(uuid.uuid4())
    assert ab_ops.upsert_asset_catalog("Props/A", catalog_uuid=u1, library_path=str(lib_dir))["success"] is True
    assert ab_ops.upsert_asset_catalog("Props/B", catalog_uuid=u2, library_path=str(lib_dir))["success"] is True
    conflict = ab_ops.upsert_asset_catalog("Props/B", catalog_uuid=u1, library_path=str(lib_dir))
    assert conflict["success"] is False
    cats = ab_ops.list_asset_catalogs(library_path=str(lib_dir))["context"]["catalogs"]
    assert {(entry["uuid"], entry["path"]) for entry in cats} == {(u1, "Props/A"), (u2, "Props/B")}

    # Invalid catalog_id must fail before marking; empty string clears to zero UUID
    col = _FakeCollection("CatTarget", bpy_data=bpy.data)
    bpy.data.collections["CatTarget"] = col
    bad_cat = ab_ops.mark_datablock_asset(data_type="collections", name="CatTarget", catalog_id="not-a-uuid")
    assert bad_cat["success"] is False
    assert col.asset_data is None

    ok_cat = ab_ops.mark_datablock_asset(data_type="collections", name="CatTarget", catalog_id=u1.upper())
    assert ok_cat["success"] is True
    assert ok_cat["context"]["asset"]["catalog_id"] == u1

    cleared_cat = ab_ops.update_datablock_asset_metadata(data_type="collections", name="CatTarget", catalog_id="")
    assert cleared_cat["success"] is True
    assert cleared_cat["context"]["asset"]["catalog_id"] == "00000000-0000-0000-0000-000000000000"

    # Simulate Blender silently ignoring catalog_id write even for a valid UUID
    class _IgnoringCatalogAssetData(_FakeAssetData):
        @property
        def catalog_id(self) -> str:
            return "00000000-0000-0000-0000-000000000000"

        @catalog_id.setter
        def catalog_id(self, value: str) -> None:
            pass

    col.asset_data = _IgnoringCatalogAssetData()
    ignored_res = ab_ops.update_datablock_asset_metadata(data_type="collections", name="CatTarget", catalog_id=u2)
    assert ignored_res["success"] is False


def test_linked_only_indirect_make_local_and_readonly_target_collection(monkeypatch, tmp_path):
    bpy = _make_fake_bpy(tmp_path, version=(4, 5, 13))
    _install_bpy(monkeypatch, bpy)

    # Local-only collection: create_override=False allowed, create_override=True rejected
    local_only = _FakeCollection("LocalOnly", library=None, bpy_data=bpy.data)
    bpy.data.collections.link(local_only)

    inst_local = lo_ops.instantiate_linked_collection(collection_name="LocalOnly", create_override=False)
    assert inst_local["success"] is True
    assert inst_local["context"]["override_created"] is False

    before_objects = len(bpy.data.objects)
    inst_ov_local = lo_ops.instantiate_linked_collection(collection_name="LocalOnly", create_override=True)
    assert inst_ov_local["success"] is False
    assert len(bpy.data.objects) == before_objects

    # create_library_override on local-only collection also fails clearly
    ov_local = lo_ops.create_library_override(data_type="collections", name="LocalOnly")
    assert ov_local["success"] is False
    assert "local" in ov_local["error"].lower()

    # Indirect linked data-block where make_local() returns the still-linked ID
    src_blend = tmp_path / "indirect.blend"
    src_blend.write_bytes(b"BLENDER")
    lib = _FakeLibrary("indirect.blend", str(src_blend))
    bpy.data.libraries.append(lib)

    class _StickyIndirectCollection(_FakeCollection):
        def make_local(self, clear_proxy=False, clear_liboverride=True, clear_asset_data=False):
            return self

    indirect_col = _StickyIndirectCollection("IndirectCol", library=lib, bpy_data=bpy.data)
    indirect_col.is_library_indirect = True
    bpy.data.collections.link(indirect_col)

    stuck = lo_ops.make_datablock_local("collections", "IndirectCol", confirm_make_local=True)
    assert stuck["success"] is False
    assert stuck["context"]["local_override"]["is_local_data"] is False

    # Read-only target_collection (linked or override) must fail before creating objects or importing
    linked_target = _FakeCollection("LinkedTarget", library=lib, bpy_data=bpy.data)
    ov_target = _FakeCollection("OverrideTarget", library=None, bpy_data=bpy.data)
    ov_target.override_library = _FakeOverrideLibrary(
        linked_target, data_container=bpy.data.collections, owner=ov_target
    )
    bpy.data.collections.link(linked_target)
    bpy.data.collections.link(ov_target)

    obj_count = len(bpy.data.objects)
    assert lo_ops.instantiate_linked_collection("LocalOnly", target_collection="LinkedTarget")["success"] is False
    assert lo_ops.instantiate_linked_collection("LocalOnly", target_collection="OverrideTarget")["success"] is False
    assert len(bpy.data.objects) == obj_count

    load_count = len(bpy.data.libraries_load_calls)
    assert (
        lo_ops.import_library_hierarchy(
            filepath=str(src_blend),
            mode="link",
            data_type="collections",
            names=["CrateCol"],
            link_to_scene=True,
            target_collection="LinkedTarget",
        )["success"]
        is False
    )
    assert (
        lo_ops.import_library_hierarchy(
            filepath=str(src_blend),
            mode="link",
            data_type="collections",
            names=["CrateCol"],
            link_to_scene=True,
            target_collection="OverrideTarget",
        )["success"]
        is False
    )
    assert len(bpy.data.libraries_load_calls) == load_count


def test_atomic_write_text_preserves_posix_mode(monkeypatch, tmp_path):
    target = tmp_path / "blender_assets.cats.txt"
    target.write_text("VERSION 1\n", encoding="utf-8")
    chmod_calls = []
    real_chmod = os.chmod

    monkeypatch.setattr(ab_ops.os, "name", "posix")
    monkeypatch.setattr(ab_ops.stat, "S_IMODE", lambda _mode: 0o664)
    monkeypatch.setattr(ab_ops.os, "chmod", lambda path, mode: chmod_calls.append((path, mode)))
    ab_ops._atomic_write_text(target, "VERSION 1\nupdated\n")
    assert chmod_calls and chmod_calls[-1][1] == 0o664
    monkeypatch.setattr(ab_ops.os, "chmod", real_chmod)
