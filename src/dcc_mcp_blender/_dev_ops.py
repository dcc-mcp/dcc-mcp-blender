"""Development and diagnostics helpers for Blender MCP workflows."""

from __future__ import annotations

import importlib
import importlib.metadata
import io
import platform
import runpy
import shutil
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, Iterable, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

_DEBUG_SERVER: Dict[str, Any] = {}

_SCALARS = (type(None), bool, int, float, str)


def _type_name(value: Any) -> str:
    cls = type(value)
    return f"{cls.__module__}.{cls.__qualname__}"


def _jsonable(value: Any) -> Any:
    """Preserve plain data without formatting an expired Blender RNA handle."""
    kind = type(value)
    if value is None or issubclass(kind, (str, int, float)):
        return value
    if issubclass(kind, dict):
        names = {str(key) for key in dict.__iter__(value) if type(key) in _SCALARS}
        output = {}
        for index, (key, item) in enumerate(dict.items(value)):
            if type(key) in _SCALARS:
                name = str(key)
            else:
                name = f"<{_type_name(key)} key {index}>"
                while name in names:
                    name += "#"
                names.add(name)
            output[name] = _jsonable(item)
        return output
    for sequence_type in (list, tuple, set):
        if issubclass(kind, sequence_type):
            return [_jsonable(item) for item in sequence_type.__iter__(value)]
    if kind in (bytes, bytearray, range):
        return repr(value)
    # Even repr() can enter Blender's native code after the script has freed
    # its evaluated mesh. The Python wrapper's type remains safe to report.
    return f"<{_type_name(value)}>"


def _module_version(package_name: str) -> Optional[str]:
    try:
        return importlib.metadata.version(package_name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _iterable(value: Any) -> Iterable[Any]:
    if value is None:
        return []
    try:
        return list(value)
    except TypeError:
        return []


def _package_versions() -> Dict[str, Optional[str]]:
    return {
        "dcc-mcp-blender": _module_version("dcc-mcp-blender"),
        "dcc-mcp-core": _module_version("dcc-mcp-core"),
        "debugpy": _module_version("debugpy"),
        "pytest": _module_version("pytest"),
    }


def attach_project(project_root: str, extra_paths: Optional[List[str]] = None) -> dict:
    """Attach a project checkout to ``sys.path`` for live add-on debugging."""
    try:
        root_path = Path(project_root).expanduser().resolve()
        paths = [root_path]
        if extra_paths:
            for extra_path in extra_paths:
                candidate = Path(extra_path).expanduser()
                paths.append(candidate if candidate.is_absolute() else root_path / candidate)

        added = []
        existing = []
        missing = []
        package_paths_added = []
        package_paths_existing = []
        for raw_path in paths:
            resolved = str(raw_path.resolve())
            if not Path(resolved).exists():
                missing.append(resolved)
                continue
            if resolved in sys.path:
                existing.append(resolved)
            else:
                sys.path.insert(0, resolved)
                added.append(resolved)

            package_path = Path(resolved) / "dcc_mcp_blender"
            if not package_path.is_dir():
                continue

            package = sys.modules.get("dcc_mcp_blender")
            package_search_path = getattr(package, "__path__", None)
            if package_search_path is None:
                continue

            package_path_string = str(package_path)
            if package_path_string in package_search_path:
                package_paths_existing.append(package_path_string)
            else:
                package_search_path.append(package_path_string)
                package_paths_added.append(package_path_string)

        return skill_success(
            "Attached project paths",
            project_root=str(root_path),
            added=added,
            existing=existing,
            missing=missing,
            package_paths_added=package_paths_added,
            package_paths_existing=package_paths_existing,
            sys_path_head=sys.path[:10],
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to attach project")


def reload_modules(
    module_names: Optional[List[str]] = None,
    package_prefix: Optional[str] = None,
) -> dict:
    """Reload explicit modules or loaded modules matching a package prefix."""
    try:
        targets: List[str] = []
        if module_names:
            targets.extend(module_names)
        if package_prefix:
            prefix = package_prefix.rstrip(".")
            targets.extend(name for name in sys.modules if name == prefix or name.startswith(f"{prefix}."))
        targets = sorted(set(targets), key=lambda name: name.count("."), reverse=True)
        if not targets:
            return skill_error(
                "No modules selected",
                "Pass module_names or package_prefix to reload development modules.",
            )

        reloaded = []
        imported = []
        errors = []
        for name in targets:
            try:
                module = sys.modules.get(name)
                if module is None:
                    importlib.import_module(name)
                    imported.append(name)
                else:
                    importlib.reload(module)
                    reloaded.append(name)
            except Exception as exc:
                errors.append({"module": name, "error": repr(exc), "traceback": traceback.format_exc()})

        if errors:
            return skill_error(
                "Some modules failed to reload",
                "One or more modules raised during import or reload.",
                reloaded=reloaded,
                imported=imported,
                errors=errors,
            )
        return skill_success(
            "Modules reloaded",
            reloaded=reloaded,
            imported=imported,
            count=len(reloaded) + len(imported),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to reload modules")


def _check_import_module(args: Dict[str, Any]) -> dict:
    module_name = args.get("module") or args.get("module_name")
    if not module_name:
        return skill_error("Missing module", "Pass args.module for import_module.")
    module = importlib.import_module(str(module_name))
    return skill_success(
        f"Imported {module_name}",
        module=str(module_name),
        file=getattr(module, "__file__", None),
        package=getattr(module, "__package__", None),
    )


def _check_python_environment(args: Dict[str, Any]) -> dict:
    return get_python_environment(include_sys_path=bool(args.get("include_sys_path", False)))


def _check_addon_status(args: Dict[str, Any]) -> dict:
    addon_module = args.get("addon_module") or args.get("module")
    if not addon_module:
        return skill_error("Missing add-on module", "Pass args.addon_module for addon_status.")
    return get_addon_status(str(addon_module))


def _check_sleep(args: Dict[str, Any]) -> dict:
    seconds = float(args.get("seconds", 0))
    time.sleep(seconds)
    return skill_success("Sleep check completed", seconds=seconds)


_CHECKS = {
    "import_module": _check_import_module,
    "python_environment": _check_python_environment,
    "addon_status": _check_addon_status,
    "sleep": _check_sleep,
}


def run_check(command_name: str, args: Optional[Dict[str, Any]] = None, timeout_secs: Optional[float] = 30.0) -> dict:
    """Run a named in-process development check with a timeout envelope."""
    check = _CHECKS.get(command_name)
    if check is None:
        return skill_error(
            f"Unknown check: {command_name}",
            f"Expected one of {sorted(_CHECKS)}.",
            available=sorted(_CHECKS),
        )

    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="blender-dev-check")
    future = executor.submit(check, args or {})
    timed_out = False
    try:
        timeout = 30.0 if timeout_secs is None else max(float(timeout_secs), 0.001)
        return future.result(timeout=timeout)
    except TimeoutError:
        timed_out = True
        future.cancel()
        return skill_error(
            f"Check timed out: {command_name}",
            f"The check exceeded {timeout_secs} seconds.",
            timeout_secs=timeout_secs,
            command_name=command_name,
        )
    except Exception as exc:
        return skill_exception(exc, message=f"Check failed: {command_name}")
    finally:
        executor.shutdown(wait=not timed_out, cancel_futures=True)


def _call_with_args(function: Any, args: Any) -> Any:
    if args is None:
        return function()
    if isinstance(args, dict):
        return function(**args)
    if isinstance(args, list):
        return function(*args)
    return function(args)


def run_entrypoint(module: str, function: str, args: Any = None) -> dict:
    """Import a module and run a named function for reproducible add-on checks."""
    try:
        imported = importlib.import_module(module)
        entrypoint = getattr(imported, function, None)
        if not callable(entrypoint):
            return skill_error(
                f"Entrypoint not callable: {module}.{function}", "The named attribute is missing or not callable."
            )

        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            result = _call_with_args(entrypoint, args)
        return skill_success(
            f"Ran {module}.{function}",
            module=module,
            function=function,
            stdout=stdout_buf.getvalue(),
            stderr=stderr_buf.getvalue(),
            result=_jsonable(result),
        )
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to run {module}.{function}")


def run_script(path: str, args: Any = None) -> dict:
    """Execute a script and return its plain globals, with type labels for opaque objects."""
    try:
        script_path = Path(path).expanduser().resolve()
        if not script_path.exists():
            return skill_error(f"Script not found: {path}", f"No file exists at {script_path}.")
        if script_path.suffix != ".py":
            return skill_error(f"Unsupported script file: {path}", "Only Python .py scripts can be run by this tool.")

        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        old_argv = sys.argv[:]
        argv = args if isinstance(args, list) else []
        sys.argv = [str(script_path), *[str(item) for item in argv]]
        try:
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                globals_after = runpy.run_path(str(script_path), init_globals={"ARGS": args}, run_name="__main__")
        finally:
            sys.argv = old_argv

        interesting_globals = {
            key: _jsonable(value)
            for key, value in globals_after.items()
            if not key.startswith("__") and not isinstance(value, ModuleType)
        }
        return skill_success(
            f"Ran script {script_path.name}",
            path=str(script_path),
            stdout=stdout_buf.getvalue(),
            stderr=stderr_buf.getvalue(),
            globals=interesting_globals,
            result=interesting_globals.get("result"),
        )
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to run script {path}")


def _addon_bl_info(module: Any) -> Dict[str, Any]:
    try:
        import addon_utils

        info = addon_utils.module_bl_info(module)
    except Exception:
        info = getattr(module, "bl_info", {}) or {}
    return _jsonable(info) if isinstance(info, dict) else {}


def _addon_modules() -> List[Any]:
    """Return the cached add-on module list.

    addon_utils caches the list, so a call here does not see a module that was
    just installed or removed. Call ``_refresh_addon_modules()`` first when the
    result needs to reflect a change made in this session, otherwise checks such
    as "is it installed" silently answer from stale data.
    """
    import addon_utils

    return list(addon_utils.modules(refresh=False))


def _refresh_addon_modules() -> List[Any]:
    """Rescan the add-on paths and return the refreshed module list."""
    import addon_utils

    return list(addon_utils.modules(refresh=True))


def _addon_status_data(addon_module: str) -> Dict[str, Any]:
    import addon_utils

    loaded, enabled = addon_utils.check(addon_module)
    module = next(
        (candidate for candidate in _addon_modules() if getattr(candidate, "__name__", None) == addon_module), None
    )
    info = _addon_bl_info(module) if module is not None else {}
    return {
        "addon_module": addon_module,
        "installed": module is not None,
        "loaded": bool(loaded),
        "enabled": bool(enabled),
        "name": info.get("name") or addon_module,
        "version": info.get("version"),
        "category": info.get("category"),
        "description": info.get("description"),
        "file": getattr(module, "__file__", None) if module is not None else None,
    }


def list_addons(filter: Optional[str] = None) -> dict:
    """List available Blender add-ons with enabled/loaded state."""
    try:
        query = (filter or "").lower()
        addons = []
        for module in _addon_modules():
            module_name = getattr(module, "__name__", "")
            info = _addon_bl_info(module)
            display_name = str(info.get("name") or module_name)
            if query and query not in module_name.lower() and query not in display_name.lower():
                continue
            addons.append(_addon_status_data(module_name))

        return skill_success(
            f"Found {len(addons)} add-ons",
            count=len(addons),
            addons=addons,
            filter=filter,
        )
    except ImportError:
        return skill_error("Blender add-on utilities unavailable", "addon_utils could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to list add-ons")


def get_addon_status(addon_module: str) -> dict:
    """Return structured status for a Blender add-on module."""
    try:
        status = _addon_status_data(addon_module)
        return skill_success(
            f"Add-on status retrieved for {addon_module}",
            **status,
        )
    except ImportError:
        return skill_error("Blender add-on utilities unavailable", "addon_utils could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to get add-on status for {addon_module}")


def enable_addon(addon_module: str) -> dict:
    """Enable a Blender add-on and report before/after state."""
    try:
        import bpy

        before = _addon_status_data(addon_module)
        try:
            bpy.ops.preferences.addon_enable(module=addon_module)
        except Exception as exc:
            if not before.get("enabled"):
                try:
                    bpy.ops.preferences.addon_disable(module=addon_module)
                except Exception:
                    pass
            after = _addon_status_data(addon_module)
            return skill_exception(exc, message=f"Failed to enable add-on {addon_module}", before=before, after=after)

        after = _addon_status_data(addon_module)
        if not after.get("enabled"):
            return skill_error(
                f"Add-on was not enabled: {addon_module}",
                "Blender completed the enable operation but the add-on is still disabled.",
                before=before,
                after=after,
            )
        return skill_success(f"Enabled add-on {addon_module}", before=before, after=after)
    except ImportError:
        return skill_error("Blender not available", "bpy or addon_utils could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to enable add-on {addon_module}")


def disable_addon(addon_module: str) -> dict:
    """Disable a Blender add-on and report before/after state."""
    try:
        import bpy

        before = _addon_status_data(addon_module)
        try:
            bpy.ops.preferences.addon_disable(module=addon_module)
        except Exception as exc:
            after = _addon_status_data(addon_module)
            return skill_exception(exc, message=f"Failed to disable add-on {addon_module}", before=before, after=after)

        after = _addon_status_data(addon_module)
        if after.get("enabled"):
            return skill_error(
                f"Add-on was not disabled: {addon_module}",
                "Blender completed the disable operation but the add-on is still enabled.",
                before=before,
                after=after,
            )
        return skill_success(f"Disabled add-on {addon_module}", before=before, after=after)
    except ImportError:
        return skill_error("Blender not available", "bpy or addon_utils could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to disable add-on {addon_module}")


def _area_context(screen_name: str, area: Any) -> Dict[str, Any]:
    spaces = _iterable(getattr(area, "spaces", []))
    active_space = getattr(getattr(area, "spaces", None), "active", None)
    if active_space is None and spaces:
        active_space = spaces[0]
    regions = _iterable(getattr(area, "regions", []))
    return {
        "screen": screen_name,
        "area_type": getattr(area, "type", None),
        "region_types": [getattr(region, "type", None) for region in regions],
        "space_types": [getattr(space, "type", None) for space in spaces],
        "active_space_type": getattr(active_space, "type", None) if active_space is not None else None,
    }


def capture_ui_snapshot(area_filter: Optional[str] = None) -> dict:
    """Return structured Blender UI/window/screen metadata."""
    try:
        import bpy

        query = (area_filter or "").lower()
        screens = []
        for screen in _iterable(getattr(bpy.data, "screens", [])):
            screen_name = getattr(screen, "name", "")
            areas = []
            for area in _iterable(getattr(screen, "areas", [])):
                area_type = str(getattr(area, "type", ""))
                if query and query not in area_type.lower() and query not in screen_name.lower():
                    continue
                areas.append(_area_context(screen_name, area))
            if areas or not query:
                screens.append({"name": screen_name, "areas": areas, "area_count": len(areas)})

        windows = []
        window_manager = getattr(bpy.context, "window_manager", None)
        for window in _iterable(getattr(window_manager, "windows", [])):
            screen = getattr(window, "screen", None)
            windows.append({"screen": getattr(screen, "name", None)})

        return skill_success(
            "Captured Blender UI snapshot",
            is_background=bool(getattr(bpy.app, "background", False)),
            window_count=len(windows),
            windows=windows,
            screens=screens,
            screen_count=len(screens),
            area_filter=area_filter,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to capture UI snapshot")


def find_ui_elements(query: str, area_filter: Optional[str] = None) -> dict:
    """Find structured UI metadata entries matching a query."""
    try:
        if not query:
            return skill_error("Missing UI query", "Pass a non-empty query string.")
        snapshot = capture_ui_snapshot(area_filter=area_filter)
        if not snapshot.get("success"):
            return snapshot

        needle = query.lower()
        matches = []
        for screen in snapshot.get("context", {}).get("screens", []):
            screen_name = str(screen.get("name") or "")
            if needle in screen_name.lower():
                matches.append({"kind": "screen", "screen": screen_name})
            for area in screen.get("areas", []):
                area_type = str(area.get("area_type") or "")
                if needle in area_type.lower():
                    matches.append({"kind": "area", "screen": screen_name, "area_type": area_type})
                for region_type in area.get("region_types", []):
                    if needle in str(region_type).lower():
                        matches.append(
                            {
                                "kind": "region",
                                "screen": screen_name,
                                "area_type": area_type,
                                "region_type": region_type,
                            }
                        )
                for space_type in area.get("space_types", []):
                    if needle in str(space_type).lower():
                        matches.append(
                            {
                                "kind": "space",
                                "screen": screen_name,
                                "area_type": area_type,
                                "space_type": space_type,
                            }
                        )

        return skill_success(
            f"Found {len(matches)} UI metadata matches",
            query=query,
            area_filter=area_filter,
            count=len(matches),
            matches=matches,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to find UI elements")


def start_debug_server(host: str = "127.0.0.1", port: int = 5678) -> dict:
    """Start a debugpy listener if debugpy is available."""
    try:
        import debugpy

        if _DEBUG_SERVER.get("listening"):
            return skill_success("Debug server already listening", **_DEBUG_SERVER)

        address: Tuple[str, int] = (host, int(port))
        debugpy.listen(address)
        _DEBUG_SERVER.update({"listening": True, "host": host, "port": int(port), "backend": "debugpy"})
        return skill_success("Debug server listening", **_DEBUG_SERVER)
    except ImportError:
        return skill_error(
            "debugpy unavailable", "Install debugpy in Blender's Python environment to start a debug server."
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to start debug server")


def get_python_environment(include_sys_path: bool = True) -> dict:
    """Return Blender Python and package environment diagnostics."""
    try:
        import bpy

        blender = {
            "version": getattr(bpy.app, "version_string", None),
            "version_tuple": list(getattr(bpy.app, "version", ())),
            "binary_path": getattr(bpy.app, "binary_path", None),
            "background": bool(getattr(bpy.app, "background", False)),
        }
    except ImportError:
        blender = {"available": False}

    context = {
        "python_version": sys.version,
        "python_executable": sys.executable,
        "prefix": sys.prefix,
        "base_prefix": getattr(sys, "base_prefix", None),
        "platform": platform.platform(),
        "packages": _package_versions(),
        "blender": blender,
    }
    if include_sys_path:
        context["sys_path"] = list(sys.path)
    return skill_success("Python environment retrieved", **context)


def install_addon(
    file_path: Optional[str] = None,
    addon_module: Optional[str] = None,
    overwrite: bool = False,
    enable: bool = True,
) -> dict:
    """Install a Blender add-on from a .py file or a .zip bundle.

    Args:
        file_path: The ``.py`` single-file add-on or ``.zip`` bundle to install.
            Required. Reinstall an add-on Blender already knows by passing its
            file again with ``overwrite=True``; a file dropped into an add-on
            directory by other means is picked up by ``refresh_addons``.
        addon_module: Expected module name after install, for example
            ``io_scene_gltf2`` or ``my_addon``. Blender derives this from the
            file name when omitted, but the derived name does not always match
            the package inside an archive, so an explicit name is safer.
        overwrite: Replace an already installed copy of the same add-on.
        enable: Enable the add-on right after installing it.
    """
    # A source is mandatory: installing without one would call
    # addon_install(filepath="") and fail inside Blender rather than here, and
    # there is nothing to reinstall from. Reinstalling an add-on Blender
    # already knows is done by passing its file again with overwrite=true.
    if not file_path:
        return skill_error(
            "No add-on file supplied",
            "install_addon needs file_path (a .py or .zip). To reinstall an add-on Blender "
            "already knows, pass its file again with overwrite=true. To make a manually "
            "dropped file visible instead, use refresh_addons.",
        )

    path = Path(file_path).expanduser()
    if not path.exists():
        return skill_error(f"Add-on file not found: {path}", f"No file or directory at '{path}'.")
    if path.is_dir():
        return skill_error(
            f"Add-on source is a directory: {path}",
            "Pass a .py single-file add-on or a .zip bundle; a plain directory is not installable.",
        )
    if path.suffix.lower() not in {".py", ".zip"}:
        return skill_error(
            f"Unsupported add-on file: {path.name}",
            "Blender installs .py single-file add-ons and .zip bundles.",
        )

    try:
        import bpy

        try:
            bpy.ops.preferences.addon_install(filepath=str(path), overwrite=bool(overwrite))
        except Exception as exc:
            return skill_exception(exc, message=f"Failed to install add-on from {path}")

        # Installing does not refresh the module cache, so a freshly installed
        # add-on is invisible until the list is refreshed.
        try:
            bpy.ops.preferences.addon_refresh()
        except Exception:
            pass
        try:
            _refresh_addon_modules()
        except Exception:
            pass

        # Without addon_module there is nothing to confirm: the derived name is
        # not reported back, because it routinely differs from the package name.
        if addon_module is None:
            return skill_success(
                f"Installed add-on from {path.name}",
                file_path=str(path),
                module=None,
                enabled=False,
                refreshed=True,
                prompt=(
                    "Pass addon_module to confirm and enable the installed add-on; the module "
                    "name Blender derives from a zip does not always match its package."
                ),
            )
        resolved = addon_module

        status = _addon_status_data(resolved)
        if not status.get("installed"):
            return skill_error(
                f"Installed add-on not found: {resolved}",
                f"Blender installed the file but no module named '{resolved}' is registered. "
                "The module name derived from an archive does not always match its package, "
                "so pass addon_module explicitly or check the name with list_addons.",
            )

        if not enable:
            return skill_success(
                f"Installed add-on {resolved}",
                module=resolved,
                enabled=False,
                status=status,
                prompt=f"Use enable_addon('{resolved}') to activate it.",
            )

        before = _addon_status_data(resolved)
        try:
            bpy.ops.preferences.addon_enable(module=resolved)
        except Exception as exc:
            return skill_exception(
                exc,
                message=f"Installed but failed to enable add-on {resolved}",
                before=before,
                after=_addon_status_data(resolved),
            )
        after = _addon_status_data(resolved)
        if not after.get("enabled"):
            return skill_error(
                f"Add-on was not enabled: {resolved}",
                "Blender completed the enable operation but the add-on is still disabled.",
                before=before,
                after=after,
            )
        return skill_success(f"Installed and enabled add-on {resolved}", before=before, after=after)
    except ImportError:
        return skill_error("Blender not available", "bpy or addon_utils could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to install add-on {path if path else addon_module}")


def remove_addon(addon_module: str) -> dict:
    """Disable and uninstall a Blender add-on.

    Blender's own addon_remove operator calls ``context.area.tag_redraw()``,
    which is None under ``blender --background``, so the operator raises an
    AttributeError there. Since background mode is how this adapter normally
    runs, this disables through the operator (which does work headless), then
    removes the module files directly and refreshes the cache. Removal is
    confirmed afterwards, so a silent no-op is not possible.

    Args:
        addon_module: Module name of the installed add-on, for example
            ``io_scene_gltf2``.
    """
    try:
        import bpy

        before = _addon_status_data(addon_module)
        if before.get("enabled"):
            try:
                bpy.ops.preferences.addon_disable(module=addon_module)
            except Exception as exc:
                return skill_exception(
                    exc,
                    message=f"Failed to disable add-on {addon_module} before removing it",
                    before=before,
                    after=_addon_status_data(addon_module),
                )

        removed_paths = _delete_addon_files(addon_module)

        # Both the operator and the file deletion leave the module cache stale,
        # so the post-condition would otherwise still report it as installed.
        try:
            bpy.ops.preferences.addon_refresh()
        except Exception:
            pass
        try:
            _refresh_addon_modules()
        except Exception:
            pass

        after = _addon_status_data(addon_module)
        if after.get("installed"):
            return skill_error(
                f"Add-on was not removed: {addon_module}",
                "The add-on is still registered after deleting its files. Another "
                "installed copy may exist, or Blender could not write to the add-on "
                "directory.",
                before=before,
                after=after,
                removed_paths=removed_paths,
            )
        return skill_success(
            f"Removed add-on {addon_module}",
            before=before,
            after=after,
            removed_paths=removed_paths,
            prompt="Use list_addons to confirm the add-on is gone.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy or addon_utils could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to remove add-on {addon_module}")


def _delete_addon_files(addon_module: str) -> List[str]:
    """Delete an add-on's module file or package directory and return the paths.

    Returns an empty list when the module is not on disk, which is not an error:
    an add-on can be built into Blender or installed somewhere else.
    """
    import addon_utils

    removed: List[str] = []
    module = next(
        (candidate for candidate in _addon_modules() if getattr(candidate, "__name__", None) == addon_module), None
    )
    if module is None:
        return removed

    file_path = getattr(module, "__file__", None)
    if not file_path:
        return removed

    path = Path(file_path)
    if path.name == "__init__.py":
        # A package: remove the whole directory.
        target: Path = path.parent
        shutil.rmtree(target, ignore_errors=True)
        removed.append(str(target))
    elif path.exists():
        path.unlink()
        removed.append(str(path))

    if removed:
        addon_utils.modules(refresh=True)
    return removed


def refresh_addons() -> dict:
    """Rescan the add-on paths so newly dropped files become visible.

    Installing from disk or copying a file into an add-on directory leaves
    Blender's cached module list stale until it is refreshed. Returns the
    add-on count before and after so a caller can see what appeared.
    """
    try:
        import bpy

        before_count = len(_addon_modules())
        try:
            bpy.ops.preferences.addon_refresh()
        except Exception as exc:
            return skill_exception(exc, message="Failed to refresh add-ons")
        # The operator updates Blender's state, but addon_utils keeps its own
        # cache; without refresh=True here the after count never changes.
        after_count = len(_refresh_addon_modules())
        return skill_success(
            f"Refreshed add-ons ({before_count} -> {after_count})",
            before_count=before_count,
            after_count=after_count,
            added=max(0, after_count - before_count),
            prompt="Use list_addons to inspect the refreshed list.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy or addon_utils could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to refresh add-ons")
