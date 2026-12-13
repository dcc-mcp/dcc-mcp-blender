"""Regression tests for the packaged Blender add-on entrypoint."""

from __future__ import annotations

import ast
import contextlib
import hashlib
import importlib.util
import os
import pathlib
import re
import sys
import zipfile
from http.client import IncompleteRead
from types import ModuleType, SimpleNamespace

import pytest

ROOT = pathlib.Path(__file__).parent.parent
ADDON_ENTRY = ROOT / "packaging" / "addon_entry" / "__init__.py"


def _load_unsigned_pe_fixture():
    path = ROOT / "packaging" / "unsigned_pe_fixture.py"
    spec = importlib.util.spec_from_file_location("unsigned_pe_fixture_for_tests", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


UNSIGNED_PE = _load_unsigned_pe_fixture().UNSIGNED_PE


def _get_addon_version():
    """Extract the addon version from the __addon_version__ variable."""
    src = ADDON_ENTRY.read_text(encoding="utf-8")
    m = re.search(r'__addon_version__\s*=\s*"(\d+\.\d+\.\d+)"', src)
    assert m, "could not find __addon_version__ in packaging/addon_entry/__init__.py"
    return m.group(1)


def _parse_version_tuple(version_str: str):
    return tuple(int(x) for x in version_str.split("."))


def _load_assemble_zip_module():
    path = ROOT / "packaging" / "assemble_zip.py"
    spec = importlib.util.spec_from_file_location("assemble_zip_for_addon_tests", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _manifest_wheels(manifest: str):
    return re.findall(r'"\.\/(wheels\/dcc_mcp_core-[^"]+\.whl)"', manifest)


def _write_fake_core_wheel(path: pathlib.Path, members: tuple[str, ...] = ()) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("dcc_mcp_core/__init__.py", "")
        for member in members:
            archive.writestr(member, b"MZ")


def test_addon_entry_bl_info_version_is_static_tuple_literal():
    """Blender parses ``bl_info`` via AST, so version must not be computed."""
    tree = ast.parse(ADDON_ENTRY.read_text(encoding="utf-8"))
    bl_info = next(node for node in tree.body if isinstance(node, ast.Assign) and node.targets[0].id == "bl_info")
    version_node = next(
        value
        for key, value in zip(bl_info.value.keys, bl_info.value.values)
        if isinstance(key, ast.Constant) and key.value == "version"
    )

    assert isinstance(version_node, ast.Tuple)
    assert ast.literal_eval(version_node) == _parse_version_tuple(_get_addon_version())


def test_extension_and_legacy_addon_share_the_product_label_and_keep_the_extension_id():
    tree = ast.parse(ADDON_ENTRY.read_text(encoding="utf-8"))
    info = next(node for node in tree.body if isinstance(node, ast.Assign) and node.targets[0].id == "bl_info")
    metadata = ast.literal_eval(info.value)
    manifest = ADDON_ENTRY.with_name("blender_manifest.toml").read_text(encoding="utf-8")
    assert 'id = "dcc_mcp_blender"' in manifest.splitlines()
    assert metadata["name"] == "DCC Buddy for Blender"
    assert metadata["location"] == "Top Bar > DCC Buddy"
    for key in ("name", "location"):
        assert f'{key} = "{metadata[key]}"' in manifest.splitlines()


def test_manifest_tagline_meets_blender_extensions_limit():
    manifest = (ROOT / "packaging" / "addon_entry" / "blender_manifest.toml").read_text(encoding="utf-8")
    tagline = re.search(r'^tagline\s*=\s*"([^"]+)"', manifest, re.MULTILINE)

    assert tagline is not None
    assert len(tagline.group(1)) <= 64


def test_extension_namespace_import_does_not_create_top_level_alias(monkeypatch):
    """Extension startup must keep its bundled modules in Blender's namespace."""
    extension_name = "bl_ext.user_default.dcc_mcp_blender"
    source_root = ROOT / "src" / "dcc_mcp_blender"
    fake_bpy = SimpleNamespace(types=SimpleNamespace(Operator=object, Menu=object))

    for package in ("bl_ext", "bl_ext.user_default"):
        module = ModuleType(package)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, package, module)
    for name in tuple(sys.modules):
        if name == "dcc_mcp_blender" or name.startswith("dcc_mcp_blender."):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)

    spec = importlib.util.spec_from_file_location(
        extension_name,
        ADDON_ENTRY,
        submodule_search_locations=[str(source_root)],
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, extension_name, module)
    spec.loader.exec_module(module)

    server = module._addon_module("server")

    assert server.__name__ == f"{extension_name}.server"
    assert not any(name == "dcc_mcp_blender" or name.startswith("dcc_mcp_blender.") for name in sys.modules)

    module._install_runtime_import_aliases()
    try:
        public_server = importlib.import_module("dcc_mcp_blender.server")
        assert public_server.get_server is server.get_server
        assert public_server is not server
        assert public_server._dcc_mcp_alias_target is server

        lifecycle_calls = []
        fake_bpy.ops = SimpleNamespace(
            wm=SimpleNamespace(read_factory_settings=lambda **kwargs: lifecycle_calls.append(("reset", kwargs)))
        )
        dispatcher = SimpleNamespace(start_pump=lambda: lifecycle_calls.append(("start_pump", None)))
        readiness = SimpleNamespace(
            revalidate_dispatcher=lambda: lifecycle_calls.append(("revalidate_dispatcher", None))
        )
        monkeypatch.setattr(
            server,
            "get_server",
            lambda: SimpleNamespace(_blender_dispatcher=dispatcher, readiness=readiness),
        )
        script_path = source_root / "skills" / "blender-scene" / "scripts" / "new_scene.py"
        script_spec = importlib.util.spec_from_file_location("extension_new_scene_script", script_path)
        script = importlib.util.module_from_spec(script_spec)
        script_spec.loader.exec_module(script)

        result = script.new_scene()

        assert result["success"] is True
        assert lifecycle_calls == [
            ("reset", {"use_empty": True}),
            ("start_pump", None),
            ("revalidate_dispatcher", None),
        ]
    finally:
        module._remove_runtime_import_aliases()

    assert not any(name == "dcc_mcp_blender" or name.startswith("dcc_mcp_blender.") for name in sys.modules)


def test_extension_startup_failure_removes_public_import_bridge(monkeypatch):
    """A failed enable must not leave a finder or public facade installed."""
    extension_name = "bl_ext.user_default.dcc_mcp_blender_failure"
    source_root = ROOT / "src" / "dcc_mcp_blender"
    fake_bpy = SimpleNamespace(types=SimpleNamespace(Operator=object, Menu=object))

    for package in ("bl_ext", "bl_ext.user_default"):
        module = ModuleType(package)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, package, module)
    for name in tuple(sys.modules):
        if name == "dcc_mcp_blender" or name.startswith("dcc_mcp_blender."):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    monkeypatch.delenv("DCC_MCP_UI_CONTROL_PROCESS_ID", raising=False)

    spec = importlib.util.spec_from_file_location(
        extension_name,
        ADDON_ENTRY,
        submodule_search_locations=[str(source_root)],
    )
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, extension_name, module)
    spec.loader.exec_module(module)
    original_addon_module = module._addon_module

    def addon_module(name):
        if name == "_core_compat":

            def reject_core():
                raise RuntimeError("incompatible core")

            return SimpleNamespace(require_compatible_core=reject_core)
        return original_addon_module(name)

    monkeypatch.setattr(module, "_addon_module", addon_module)

    with pytest.raises(RuntimeError, match="incompatible core"):
        module._start_server_with_host()

    assert module._runtime_import_aliases is None
    assert not any(
        getattr(finder, "canonical_package", None) == extension_name
        and getattr(finder, "public_package", None) == "dcc_mcp_blender"
        for finder in sys.meta_path
    )
    assert not any(name == "dcc_mcp_blender" or name.startswith("dcc_mcp_blender.") for name in sys.modules)


def test_assembled_addon_zip_uses_flat_importable_package_layout(tmp_path, monkeypatch):
    """The add-on package root must directly contain ``server.py`` and skills."""
    assemble_zip = _load_assemble_zip_module()
    fake_wheel = tmp_path / "dcc_mcp_core-0.19.17-cp38-abi3-win_amd64.whl"
    _write_fake_core_wheel(fake_wheel)

    monkeypatch.setattr(assemble_zip, "resolve_core_version", lambda min_version="0.19.17": "0.19.17")
    monkeypatch.setattr(assemble_zip, "download_core_wheel", lambda version, platform, dest_dir: fake_wheel)
    monkeypatch.setattr(
        assemble_zip,
        "download_gpl_distribution_license",
        lambda path: path.write_text("GNU GENERAL PUBLIC LICENSE", encoding="utf-8"),
    )

    zip_path = assemble_zip.assemble(platform="win64", output_dir=tmp_path)

    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        addon_init = zf.read("__init__.py").decode("utf-8")
        manifest = zf.read("blender_manifest.toml").decode("utf-8")

    assert "__init__.py" in names
    assert "server.py" in names
    assert "host.py" in names
    assert "_extension_imports.py" in names
    # The add-on entry replaces the library ``__init__.py``, so the public
    # surface it re-exports must ship as a sibling module at the package root.
    assert "_public_api.py" in names
    assert "skills/blender-scene/SKILL.md" in names
    assert "COPYING" in names
    assert "LICENSE-MIT" in names
    assert not any(name.startswith("dcc_mcp_blender/") for name in names)
    assert [name for name in sorted(names) if name.startswith("wheels/dcc_mcp_core-")] == [
        "wheels/dcc_mcp_core-0.19.17-cp38-abi3-win_amd64.whl"
    ]
    addon_tree = ast.parse(addon_init)
    addon_bl_info = next(
        node for node in addon_tree.body if isinstance(node, ast.Assign) and node.targets[0].id == "bl_info"
    )
    addon_version_node = next(
        value
        for key, value in zip(addon_bl_info.value.keys, addon_bl_info.value.values)
        if isinstance(key, ast.Constant) and key.value == "version"
    )
    assert isinstance(addon_version_node, ast.Tuple)
    assert ast.literal_eval(addon_version_node) == _parse_version_tuple(_get_addon_version())
    assert _manifest_wheels(manifest) == ["wheels/dcc_mcp_core-0.19.17-cp38-abi3-win_amd64.whl"]
    assert 'license = ["SPDX:GPL-3.0-or-later"]' in manifest
    assert 'platforms = ["windows-x64"]' in manifest
    assert manifest.index("wheels = [") < manifest.index("[permissions]")

    start_server = next(
        node for node in addon_tree.body if isinstance(node, ast.FunctionDef) and node.name == "_start_server_with_host"
    )
    start_source = ast.get_source_segment(addon_init, start_server)
    assert start_source.index('_addon_module("_core_compat").require_compatible_core()') < start_source.index(
        '_addon_module("host")'
    )
    assert "dcc_mcp_blender.host" not in start_source
    assert "dcc_mcp_blender.server" not in start_source


def test_manifest_platforms_follow_the_selected_wheel():
    assemble_zip = _load_assemble_zip_module()

    assert assemble_zip._manifest_platforms_for_wheel("core-cp38-abi3-win_amd64.whl") == ["windows-x64"]
    assert assemble_zip._manifest_platforms_for_wheel("core-cp38-abi3-manylinux_2_17_x86_64.whl") == ["linux-x64"]
    assert assemble_zip._manifest_platforms_for_wheel("core-cp38-abi3-macosx_11_0_universal2.whl") == [
        "macos-x64",
        "macos-arm64",
    ]


def test_distribution_license_rejects_unexpected_download(tmp_path, monkeypatch):
    assemble_zip = _load_assemble_zip_module()

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        @staticmethod
        def read():
            return b"unexpected"

    monkeypatch.setattr(assemble_zip.urllib.request, "urlopen", lambda *_args, **_kwargs: Response())

    with pytest.raises(RuntimeError, match="SHA-256"):
        assemble_zip.download_gpl_distribution_license(tmp_path / "COPYING")


def test_distribution_license_retries_incomplete_download(tmp_path, monkeypatch):
    assemble_zip = _load_assemble_zip_module()

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        @staticmethod
        def read():
            return b"complete"

    class IncompleteResponse(Response):
        @staticmethod
        def read():
            raise IncompleteRead(b"partial", 8)

    responses = iter((IncompleteResponse(), Response()))
    monkeypatch.setattr(assemble_zip.urllib.request, "urlopen", lambda *_args, **_kwargs: next(responses))
    monkeypatch.setattr(assemble_zip, "GPL_3_0_SHA256", hashlib.sha256(b"complete").hexdigest())

    destination = tmp_path / "COPYING"
    assemble_zip.download_gpl_distribution_license(destination)
    assert destination.read_bytes() == b"complete"


def test_addon_register_starts_server_with_core_backed_blender_ui_dispatcher(monkeypatch):
    """GUI add-on enable must wire the core-backed UI dispatcher before serving tools."""
    registered_classes = []
    menu_callbacks = []

    class _Menu:
        @staticmethod
        def append(fn):
            menu_callbacks.append(fn)

        @staticmethod
        def remove(fn):
            menu_callbacks.remove(fn)

    fake_bpy = SimpleNamespace(
        types=SimpleNamespace(Operator=object, Menu=object, TOPBAR_MT_blender=_Menu),
        utils=SimpleNamespace(
            register_class=lambda cls: registered_classes.append(cls),
            unregister_class=lambda cls: registered_classes.remove(cls),
        ),
    )

    spec = importlib.util.spec_from_file_location("addon_entry_for_tests", str(ADDON_ENTRY))
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    spec.loader.exec_module(mod)

    import dcc_mcp_blender.host as host_mod
    import dcc_mcp_blender.server as server_mod

    calls = []

    class _Dispatcher:
        def start(self):
            calls.append(("dispatcher.start", self))

        def stop(self):
            calls.append(("dispatcher.stop", self))

    server = SimpleNamespace(is_running=True, mcp_url="http://127.0.0.1:8765/mcp")

    def _start_server(**kwargs):
        calls.append(("start_server", kwargs))
        return server

    monkeypatch.setattr(host_mod, "BlenderUiDispatcher", _Dispatcher)
    monkeypatch.setattr(server_mod, "get_server", lambda: None)
    monkeypatch.setattr(server_mod, "start_server", _start_server)
    monkeypatch.setattr(server_mod, "stop_server", lambda: calls.append(("stop_server", None)))
    monkeypatch.setenv("DCC_MCP_BLENDER_PORT", "18765")
    monkeypatch.setenv("DCC_MCP_GATEWAY_PORT", "19765")
    monkeypatch.setenv("DCC_MCP_REGISTRY_DIR", "/tmp/dcc-mcp-registry")
    monkeypatch.delenv("DCC_MCP_UI_CONTROL_PROCESS_ID", raising=False)

    mod.register()

    assert registered_classes == list(mod._CLASSES)
    assert len(menu_callbacks) == 1
    assert [call[0] for call in calls] == ["start_server", "dispatcher.start"]
    assert calls[0][1] == {
        "gateway_port": 19765,
        "registry_dir": "/tmp/dcc-mcp-registry",
        "dispatcher": calls[1][1],
    }
    assert os.environ["DCC_MCP_UI_CONTROL_PROCESS_ID"] == str(os.getpid())

    mod.unregister()

    assert menu_callbacks == []
    assert registered_classes == []
    assert [call[0] for call in calls] == [
        "start_server",
        "dispatcher.start",
        "stop_server",
        "dispatcher.stop",
    ]


def test_addon_register_captures_and_reraises_server_start_failure(monkeypatch):
    """Extension enable failures must remain machine-readable and host-visible."""

    class _Menu:
        @staticmethod
        def append(_fn):
            pass

    fake_bpy = SimpleNamespace(
        types=SimpleNamespace(Operator=object, Menu=object, TOPBAR_MT_blender=_Menu),
        utils=SimpleNamespace(register_class=lambda _cls: None),
    )
    spec = importlib.util.spec_from_file_location("addon_entry_bootstrap_test", str(ADDON_ENTRY))
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    spec.loader.exec_module(mod)
    captured = []

    @contextlib.contextmanager
    def capture_bootstrap_errors(dcc_name, **kwargs):
        try:
            yield
        except BaseException as exc:
            captured.append((dcc_name, kwargs, exc))
            raise

    import dcc_mcp_core

    monkeypatch.setattr(dcc_mcp_core, "capture_bootstrap_errors", capture_bootstrap_errors)
    monkeypatch.setattr(
        mod,
        "_start_server_with_host",
        lambda: (_ for _ in ()).throw(RuntimeError("extension startup exploded")),
    )

    with pytest.raises(RuntimeError, match="extension startup exploded"):
        mod.register()

    assert captured[0][0] == "blender"
    assert captured[0][1]["phase"] == "startup"
    assert captured[0][2].args == ("extension startup exploded",)


def test_addon_rejects_ui_control_binding_to_another_process(monkeypatch):
    spec = importlib.util.spec_from_file_location("addon_entry_ui_scope_test", str(ADDON_ENTRY))
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(
        sys.modules,
        "bpy",
        SimpleNamespace(types=SimpleNamespace(Operator=object, Menu=object)),
    )
    spec.loader.exec_module(mod)
    monkeypatch.setenv("DCC_MCP_UI_CONTROL_PROCESS_ID", str(os.getpid() + 1))

    with pytest.raises(RuntimeError, match="must identify the current Blender process"):
        mod._bind_ui_control_to_host_process()


def test_addon_register_does_not_start_server_in_background_render_worker(monkeypatch):
    registered_classes = []

    class _Menu:
        @staticmethod
        def append(_fn):
            pass

        @staticmethod
        def remove(_fn):
            pass

    fake_bpy = SimpleNamespace(
        types=SimpleNamespace(Operator=object, Menu=object, TOPBAR_MT_blender=_Menu),
        utils=SimpleNamespace(
            register_class=lambda cls: registered_classes.append(cls),
            unregister_class=lambda cls: registered_classes.remove(cls),
        ),
    )
    spec = importlib.util.spec_from_file_location("addon_entry_background_render_test", str(ADDON_ENTRY))
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    spec.loader.exec_module(mod)
    starts = []
    monkeypatch.setattr(mod, "_start_server_with_host", lambda: starts.append(True))
    monkeypatch.setenv("DCC_MCP_BACKGROUND_RENDER", "1")

    mod.register()

    assert registered_classes == list(mod._CLASSES)
    assert starts == []


def test_addon_register_skips_server_autostart_in_background_render_worker(monkeypatch):
    """Isolated render workers must not claim the interactive MCP endpoint."""
    registered_classes = []

    class _Menu:
        @staticmethod
        def append(_fn):
            pass

        @staticmethod
        def remove(_fn):
            pass

    fake_bpy = SimpleNamespace(
        types=SimpleNamespace(Operator=object, Menu=object, TOPBAR_MT_blender=_Menu),
        utils=SimpleNamespace(
            register_class=lambda cls: registered_classes.append(cls),
            unregister_class=lambda cls: registered_classes.remove(cls),
        ),
    )

    spec = importlib.util.spec_from_file_location("addon_entry_worker_test", str(ADDON_ENTRY))
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    spec.loader.exec_module(mod)
    monkeypatch.setenv("DCC_MCP_BACKGROUND_RENDER", "1")
    monkeypatch.setattr(mod, "_start_server_with_host", lambda: (_ for _ in ()).throw(AssertionError("started")))

    mod.register()

    assert registered_classes == list(mod._CLASSES)
    mod.unregister()
    assert registered_classes == []


def _write_wheel_with_record(path: pathlib.Path, members: dict[str, bytes]) -> None:
    import base64

    rows = []
    for name, payload in sorted(members.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).rstrip(b"=").decode("ascii")
        rows.append(f"{name},sha256={digest},{len(payload)}")
    rows.append("dcc_mcp_core-0.22.5.dist-info/RECORD,,")
    all_files = dict(members)
    all_files["dcc_mcp_core-0.22.5.dist-info/RECORD"] = ("\n".join(rows) + "\n").encode("utf-8")
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in all_files.items():
            archive.writestr(name, payload)


def _write_unsigned_sample_wheel(path: pathlib.Path) -> None:
    """Write a fixed RECORD-valid wheel whose PE is deterministically unsigned.

    The negative sample is stable: it never tracks the dynamically selected
    upstream Core wheel, so the regression check stays green after upstream
    starts shipping signed wheels.
    """
    _write_wheel_with_record(path, {"dcc_mcp_core/_core.pyd": UNSIGNED_PE})


def test_verify_core_wheel_authenticode_accepts_valid_signed_wheel(tmp_path, monkeypatch):
    mod = _load_assemble_zip_module()
    wheel_path = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    _write_wheel_with_record(wheel_path, {"dcc_mcp_core/_core.pyd": b"MZ-signed"})

    monkeypatch.setattr(
        mod,
        "_verify_pe_authenticode",
        lambda pe_path, expected_publisher=None, expected_thumbprint=None, require_identity=False: {
            "Status": "Valid",
            "SignerSubject": "CN=DCC-MCP",
            "HasTimestamp": True,
        },
    )
    results = mod.verify_core_wheel_authenticode(wheel_path)
    assert len(results) == 1
    assert results[0]["Status"] == "Valid"


def test_verify_core_wheel_authenticode_rejects_record_tamper_and_unsigned(tmp_path):
    mod = _load_assemble_zip_module()
    tampered = tmp_path / "tampered.whl"
    _write_wheel_with_record(tampered, {"dcc_mcp_core/_core.pyd": b"MZ-signed"})
    with zipfile.ZipFile(tampered, "a") as archive:
        archive.writestr("dcc_mcp_core/extra.dll", b"MZ-unlisted")

    with pytest.raises(RuntimeError, match="missing from RECORD"):
        mod.verify_core_wheel_authenticode(tampered)

    if sys.platform == "win32":
        unsigned = tmp_path / "unsigned.whl"
        _write_wheel_with_record(unsigned, {"dcc_mcp_core/_core.pyd": b"MZ-unsigned"})
        with pytest.raises(RuntimeError, match="Authenticode"):
            mod.verify_core_wheel_authenticode(unsigned)


def test_release_workflow_gates_core_authenticode_behind_explicit_opt_in():
    """The fail-closed gate stays available but is enabled only when upstream ships signed wheels (P1)."""
    release_yml = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "--verify-core-authenticode" in release_yml
    assert "verify_core_authenticode" in release_yml
    # Both push-triggered and manual releases read the same enable/identity
    # policy, so enabling verification after upstream signs a wheel cannot be
    # silently skipped by the automatic release path.
    assert "inputs.verify_core_authenticode || vars.VERIFY_CORE_AUTHENTICODE" in release_yml
    assert "CORE_PUBLISHER" in release_yml
    assert "CORE_THUMBPRINT" in release_yml


def _load_verify_addon_zip_module():
    path = ROOT / "packaging" / "verify_addon_zip_core.py"
    spec = importlib.util.spec_from_file_location("verify_addon_zip_core_for_tests", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_final_win64_zip(path: pathlib.Path, wheel_path: pathlib.Path) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("blender_manifest.toml", "")
        with wheel_path.open("rb") as src:
            archive.writestr("wheels/" + wheel_path.name, src.read())


def test_final_zip_verifier_reuses_production_gate(tmp_path, monkeypatch):
    mod = _load_verify_addon_zip_module()
    wheel_path = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    _write_wheel_with_record(wheel_path, {"dcc_mcp_core/_core.pyd": b"MZ-signed"})
    zip_path = tmp_path / "dcc_mcp_blender_addon_win64_v0.2.31.zip"
    _write_final_win64_zip(zip_path, wheel_path)

    monkeypatch.setattr(
        mod,
        "verify_core_wheel_authenticode",
        lambda wheel, expected_publisher=None, expected_thumbprint=None, require_identity=False: [
            {"Status": "Valid", "SignerSubject": "CN=DCC-MCP"}
        ],
    )
    result = mod.verify_final_zip(zip_path)
    assert result["wheel_entry"] == "wheels/" + wheel_path.name
    assert result["core_member"] == mod.CORE_PYD
    assert result["record_valid"] is True
    assert result["authenticode_valid"] is True
    assert result["signer_subject"] == "CN=DCC-MCP"


def test_final_zip_verifier_rejects_missing_fixed_path(tmp_path):
    mod = _load_verify_addon_zip_module()
    wheel_path = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    _write_wheel_with_record(wheel_path, {"dcc_mcp_core/other.pyd": b"MZ-signed"})
    zip_path = tmp_path / "dcc_mcp_blender_addon_win64_v0.2.31.zip"
    _write_final_win64_zip(zip_path, wheel_path)

    with pytest.raises(RuntimeError, match="missing fixed-path member"):
        mod.verify_final_zip(zip_path)


def test_verify_final_zip_reports_unsigned_only_for_genuine_unsigned_verdict(tmp_path, monkeypatch):
    """Tool failures must not be mislabeled as a green unsigned check (P2)."""
    mod = _load_verify_addon_zip_module()
    wheel_path = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    _write_wheel_with_record(wheel_path, {"dcc_mcp_core/_core.pyd": b"MZ-signed"})
    zip_path = tmp_path / "dcc_mcp_blender_addon_win64_v0.2.31.zip"
    _write_final_win64_zip(zip_path, wheel_path)

    def fail_tool(wheel, expected_publisher=None, expected_thumbprint=None, require_identity=False):
        raise RuntimeError("Authenticode check failed for _core.pyd: pwsh not found")

    monkeypatch.setattr(mod, "verify_core_wheel_authenticode", fail_tool)
    with pytest.raises(RuntimeError, match="Authenticode check failed"):
        mod.verify_final_zip(zip_path)


@pytest.mark.skipif(sys.platform != "win32", reason="Authenticode is Windows-only")
def test_fixed_unsigned_sample_is_rejected_by_real_gate(tmp_path):
    """The fixed negative sample stays unsigned regardless of upstream releases."""
    mod = _load_verify_addon_zip_module()
    wheel_path = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    _write_unsigned_sample_wheel(wheel_path)
    zip_path = tmp_path / "dcc_mcp_blender_addon_win64_v0.2.31.zip"
    _write_final_win64_zip(zip_path, wheel_path)

    with pytest.raises(mod.UnsignedCoreWheelError, match="NotSigned"):
        mod.verify_final_zip(zip_path)


def test_verify_final_zip_unsigned_verdict_is_distinguishable(tmp_path, monkeypatch):
    """A genuine unsigned verdict raises a typed error, not a tool failure."""
    mod = _load_verify_addon_zip_module()
    wheel_path = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    _write_wheel_with_record(wheel_path, {"dcc_mcp_core/_core.pyd": b"MZ-unsigned"})
    zip_path = tmp_path / "dcc_mcp_blender_addon_win64_v0.2.31.zip"
    _write_final_win64_zip(zip_path, wheel_path)

    def unsigned_verdict(wheel, expected_publisher=None, expected_thumbprint=None, require_identity=False):
        raise RuntimeError("_core.pyd is not Authenticode-signed/valid: 'NotSigned'")

    monkeypatch.setattr(mod, "verify_core_wheel_authenticode", unsigned_verdict)
    with pytest.raises(mod.UnsignedCoreWheelError):
        mod.verify_final_zip(zip_path)


def test_record_failure_is_never_reported_as_unsigned(tmp_path, monkeypatch):
    """A RECORD integrity failure must fail as an error, not as unsigned."""
    mod = _load_verify_addon_zip_module()
    wheel_path = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    _write_wheel_with_record(wheel_path, {"dcc_mcp_core/_core.pyd": UNSIGNED_PE})
    zip_path = tmp_path / "dcc_mcp_blender_addon_win64_v0.2.31.zip"
    _write_final_win64_zip(zip_path, wheel_path)

    def record_failure(wheel, expected_publisher=None, expected_thumbprint=None, require_identity=False):
        raise RuntimeError("RECORD mismatch for 'dcc_mcp_core/_core.pyd'")

    monkeypatch.setattr(mod, "verify_core_wheel_authenticode", record_failure)
    with pytest.raises(RuntimeError, match="RECORD mismatch"):
        mod.verify_final_zip(zip_path)


def test_shadow_ci_uses_fixed_unsigned_sample_and_signed_candidate():
    """CI must pin a fixed negative sample and allow an explicit signed check (P1/P2)."""
    workflow = (ROOT / ".github" / "workflows" / "shadow-core-authenticode.yml").read_text(encoding="utf-8")
    assert "windows-latest" in workflow
    assert "build_fixture.py" in workflow
    assert "verify_addon_zip_core.py" in workflow
    assert "--expect unsigned" in workflow  # fixed sample only
    # The candidate check must accept both states explicitly rather than
    # hard-coding unsigned for a dynamically selected wheel.
    assert "candidate_expect" in workflow
    assert "options: [unsigned, signed]" in workflow
    # The dynamic candidate follows the same release policy as push/manual
    # releases: the repository enable variable selects signed vs unsigned, so
    # an ordinary PR check cannot invert once upstream ships signed wheels.
    assert "vars.VERIFY_CORE_AUTHENTICODE" in workflow
    assert "CORE_EXPECT" in workflow
    assert "--expect" in workflow
    assert "secrets." not in workflow


# ── strict release verification policy (core#3066 contract) ───────────────────


def _load_authenticode_policy_module():
    path = ROOT / "packaging" / "authenticode_policy.py"
    spec = importlib.util.spec_from_file_location("authenticode_policy_for_tests", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_signer_subject_matching_is_exact_not_substring():
    """A look-alike subject must not pass by containing the expected string."""
    policy = _load_authenticode_policy_module()
    expected = "CN=Microsoft Corporation, O=Microsoft Corp, L=Redmond, S=WA, C=US"
    assert policy.subject_matches(expected, expected) is True
    # Same components, different order: still exact after normalization.
    reordered = "O=Microsoft Corp, CN=Microsoft Corporation, C=US, S=WA, L=Redmond"
    assert policy.subject_matches(reordered, expected) is True
    # Attacker subject that merely embeds the expected name: rejected.
    assert policy.subject_matches("CN=Evil " + expected, expected) is False
    assert policy.subject_matches(None, expected) is False


def test_timestamp_classification_requires_bound_nonempty_rfc3161():
    """TimeStamperCertificate alone is not proof of an RFC 3161 stamp."""
    policy = _load_authenticode_policy_module()
    assert (
        policy.classify_timestamp_evidence({"Protocol": "RFC3161", "TokenLength": 256, "Bound": True})
        == policy.RFC3161_PROTOCOL
    )
    for evidence in (
        {"Protocol": "RFC3161", "TokenLength": 0, "Bound": True},
        {"Protocol": "RFC3161", "TokenLength": 256, "Bound": False},
        {"Protocol": "Authenticode", "TokenLength": 256, "Bound": True},
        {"Protocol": "RFC3161", "TokenLength": 256},
        {},
    ):
        assert policy.classify_timestamp_evidence(evidence) != policy.RFC3161_PROTOCOL


def test_release_verification_requires_both_identity_anchors(monkeypatch, tmp_path):
    """Enabling the strict gate with a missing publisher/thumbprint fails closed."""
    policy = _load_authenticode_policy_module()
    fake_pe = tmp_path / "_core.pyd"
    fake_pe.write_bytes(b"")
    with pytest.raises(RuntimeError, match="requires an exact.*thumbprint"):
        policy.verify_pe_signature(fake_pe, expected_publisher="CN=Only-Publisher", require_identity=True)
    with pytest.raises(RuntimeError, match="requires an exact.*publisher"):
        policy.verify_pe_signature(fake_pe, expected_thumbprint="A" * 40, require_identity=True)


def test_pe_signature_rejects_wrong_thumbprint_and_legacy_timestamp(monkeypatch, tmp_path):
    """Wrong identity and non-RFC3161 timestamps fail the strict release gate."""
    policy = _load_authenticode_policy_module()
    fake_pe = tmp_path / "_core.pyd"
    fake_pe.write_bytes(b"not a real PE")

    captured = {"script": ""}

    def fake_run(script):
        captured["script"] = script
        return {
            "Status": "Valid",
            "SignerSubject": "CN=Expected Publisher",
            "SignerThumbprint": "AA BB CC",
            "HasTimestamp": True,
        }

    monkeypatch.setattr(policy, "_run_powershell_json", fake_run)
    monkeypatch.setattr(policy, "pe_timestamp_protocol", lambda path, tp: policy.RFC3161_PROTOCOL)

    with pytest.raises(RuntimeError, match="thumbprint"):
        policy.verify_pe_signature(
            fake_pe,
            expected_publisher="CN=Expected Publisher",
            expected_thumbprint="FF" * 20,
            require_identity=True,
        )

    # With correct identity but a legacy (non RFC 3161) timestamp: rejected.
    monkeypatch.setattr(policy, "pe_timestamp_protocol", lambda path, tp: "Authenticode")
    with pytest.raises(RuntimeError, match="RFC 3161"):
        policy.verify_pe_signature(
            fake_pe,
            expected_publisher="CN=Expected Publisher",
            expected_thumbprint="AA BB CC",
            require_identity=True,
        )


def test_download_core_wheel_rejects_missing_or_invalid_sha256(tmp_path, monkeypatch):
    """PyPI must supply a well-formed SHA-256; absence is never silently accepted."""
    mod = _load_assemble_zip_module()
    fake_file = {
        "filename": "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl",
        "url": "https://example.invalid/wheel.whl",
        "digests": {},
    }
    monkeypatch.setattr(mod, "_fetch_json", lambda url: {"releases": {"0.22.5": [fake_file]}})
    monkeypatch.setattr(mod.urllib.request, "urlretrieve", lambda url, dest: pathlib.Path(dest).write_bytes(b"x"))
    with pytest.raises(RuntimeError, match="no valid SHA-256"):
        mod.download_core_wheel("0.22.5", "win64", tmp_path)

    fake_file["digests"] = {"sha256": "not-a-digest"}
    with pytest.raises(RuntimeError, match="no valid SHA-256"):
        mod.download_core_wheel("0.22.5", "win64", tmp_path)


def test_download_core_wheel_rejects_sha256_mismatch(tmp_path, monkeypatch):
    """Downloaded bytes must match the published PyPI SHA-256."""
    mod = _load_assemble_zip_module()
    fake_file = {
        "filename": "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl",
        "url": "https://example.invalid/wheel.whl",
        "digests": {"sha256": "0" * 64},
    }
    monkeypatch.setattr(mod, "_fetch_json", lambda url: {"releases": {"0.22.5": [fake_file]}})
    monkeypatch.setattr(
        mod.urllib.request,
        "urlretrieve",
        lambda url, dest: pathlib.Path(dest).write_bytes(b"tampered"),
    )
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        mod.download_core_wheel("0.22.5", "win64", tmp_path)


def test_final_zip_verifier_rejects_swapped_wheel(tmp_path):
    """The wheel inside the final ZIP must be the one selected, not a substitute."""
    mod = _load_verify_addon_zip_module()
    # Two win64 wheels in one ZIP is ambiguous and must be rejected rather
    # than picking an arbitrary one.
    wheel_a = tmp_path / "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
    wheel_b = tmp_path / "dcc_mcp_core-0.22.6-cp38-abi3-win_amd64.whl"
    _write_wheel_with_record(wheel_a, {"dcc_mcp_core/_core.pyd": b"MZ-a"})
    _write_wheel_with_record(wheel_b, {"dcc_mcp_core/_core.pyd": b"MZ-b"})
    zip_path = tmp_path / "dcc_mcp_blender_addon_win64_v0.2.31.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("blender_manifest.toml", "")
        archive.writestr("wheels/" + wheel_a.name, wheel_a.read_bytes())
        archive.writestr("wheels/" + wheel_b.name, wheel_b.read_bytes())
    with pytest.raises(RuntimeError, match="expected exactly one"):
        mod.verify_final_zip(zip_path)
