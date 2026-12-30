"""Blender MCP server — embeds a Streamable HTTP MCP server inside Blender.

Extends :class:`dcc_mcp_core.server_base.DccServerBase` with Blender-specific
skill path discovery and version detection.

All generic logic (skill registration, hot-reload, gateway failover,
action registry, lifecycle) is provided by the base class.

Usage (inside Blender Python console or startup script)::

    import dcc_mcp_blender

    # Start with an OS-assigned instance port and discover it through the gateway.
    server = dcc_mcp_blender.start_server()

    # Progressive loading — discover skills without loading them immediately
    n = server.discover_skills()        # scan paths, register tool metadata
    server.load_skill("blender-scene")  # lazy-load a specific skill on demand

    dcc_mcp_blender.stop_server()
"""

from __future__ import annotations

import inspect
import logging
import os
import sys
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional

from dcc_mcp_core import DccServerOptions, HostExecutionBridge, factory
from dcc_mcp_core.server_base import DccServerBase

from . import (
    _capability_manifest,
    _env,
    _project_tools,
    _readiness,
    _resources,
    _semantic_index,
)
from .__version__ import __version__
from ._server_leases import BlenderServerLease, _ServerLeaseManager
from .context_snapshot import BlenderContextSnapshotProvider, collect_gateway_metadata
from .host import BlenderInlineCallableDispatcher

logger = logging.getLogger(__name__)

# ── constants ────────────────────────────────────────────────────────────────

SERVER_NAME = "dcc-mcp-blender"
SERVER_VERSION = __version__
DEFAULT_PORT = 0

# Built-in skills directory shipped with this package
_BUILTIN_SKILLS_DIR = Path(__file__).resolve().parent / "skills"

# Environment variable for extra skill paths (colon/semicolon separated)
_ENV_EXTRA_SKILL_PATHS = "DCC_MCP_BLENDER_SKILL_PATHS"
_ENV_GENERIC_SKILL_PATHS = "DCC_MCP_SKILL_PATHS"

_DCC_NAME = "blender"


def _is_host_queue_dispatcher(dispatcher: Any) -> bool:
    """Return True for core QueueDispatcher / BlockingDispatcher-like objects."""
    return callable(getattr(dispatcher, "post", None)) and callable(getattr(dispatcher, "tick", None))


def _host_dispatcher_from(dispatcher: Any) -> Any | None:
    """Resolve the core host dispatcher hidden behind adapter wrappers."""
    if _is_host_queue_dispatcher(dispatcher):
        return dispatcher
    host_dispatcher = getattr(dispatcher, "host_dispatcher", None)
    if host_dispatcher is not None and _is_host_queue_dispatcher(host_dispatcher):
        return host_dispatcher
    return None


# ── options ─────────────────────────────────────────────────────────────────


@dataclass
class BlenderServerOptions:
    """Adapter-local options collapsed for the dcc-mcp-core 0.17+ server contract."""

    port: Optional[int] = None
    extra_skill_paths: Optional[List[str]] = None
    server_name: str = SERVER_NAME
    server_version: str = SERVER_VERSION
    # Gateway options
    gateway_port: Optional[int] = None
    registry_dir: Optional[str] = None
    dcc_version: Optional[str] = None
    scene: Optional[str] = None
    enable_gateway_failover: Optional[bool] = None
    # Observability options
    metrics_enabled: Optional[bool] = None
    job_storage_path: Optional[str] = None
    enable_workflows: Optional[bool] = None
    # Diagnostics options (new in 0.17+)
    dcc_pid: Optional[int] = None
    dcc_window_title: Optional[str] = None
    dcc_window_handle: Optional[int] = None
    snapshot_provider: Optional[Any] = None
    # Execution options (new in 0.17+)
    dispatcher: Optional[Any] = None  # BaseDccCallableDispatcher
    execution_bridge: Optional[Any] = None  # HostExecutionBridge
    #: Timeout budget (ms) for the default main-thread dispatcher. ``None``
    #: resolves through ``DCC_MCP_BLENDER_MAIN_THREAD_TIMEOUT_MS`` / the 30 s
    #: default. Ignored when a caller supplies its own dispatcher or bridge.
    main_thread_timeout_ms: Optional[int] = None
    gateway_remote_host: Optional[str] = None
    gateway_remote_port: Optional[int] = None

    def __post_init__(self) -> None:
        if self.gateway_remote_port is not None and (
            type(self.gateway_remote_port) is not int or not 0 <= self.gateway_remote_port <= 65535
        ):
            raise ValueError("gateway_remote_port must be an integer between 0 and 65535 or None")
        if self.gateway_remote_host is not None and (
            not isinstance(self.gateway_remote_host, str) or not self.gateway_remote_host.strip()
        ):
            raise ValueError("gateway_remote_host must be a nonempty bind address or None")
        if self.main_thread_timeout_ms is not None:
            _env.validate_main_thread_timeout_ms(self.main_thread_timeout_ms)

    def to_core_options(self) -> DccServerOptions:
        """Convert to core DccServerOptions using from_env()."""
        remote_kwargs = {
            name: value
            for name, value in (
                ("gateway_remote_host", self.gateway_remote_host),
                ("gateway_remote_port", self.gateway_remote_port),
            )
            if value is not None
        }
        if self.gateway_remote_host is None and "DCC_MCP_GATEWAY_REMOTE_HOST" in os.environ:
            remote_kwargs["gateway_remote_host"] = None
        if self.gateway_remote_port is None and "DCC_MCP_GATEWAY_REMOTE_PORT" in os.environ:
            remote_kwargs["gateway_remote_port"] = None
        if remote_kwargs:
            try:
                parameters = inspect.signature(DccServerOptions.from_env).parameters
            except (TypeError, ValueError) as exc:
                raise RuntimeError("Cannot verify dcc-mcp-core's public remote gateway options") from exc
            if not remote_kwargs.keys() <= parameters.keys():
                raise RuntimeError(
                    "Installed dcc-mcp-core lacks public remote gateway options; "
                    "upgrade Core before configuring gateway_remote_host or gateway_remote_port"
                )

        dispatcher = self.dispatcher
        execution_bridge = self.execution_bridge
        if execution_bridge is None and dispatcher is not None:
            host_dispatcher = _host_dispatcher_from(dispatcher)
            bridge_dispatcher = (
                BlenderInlineCallableDispatcher(host_dispatcher) if host_dispatcher is not None else dispatcher
            )
            execution_bridge = HostExecutionBridge(
                dispatcher=bridge_dispatcher,
                host_dispatcher=host_dispatcher,
                default_thread_affinity="main",
            )
            dispatcher = None
        elif execution_bridge is not None:
            dispatcher = None

        return DccServerOptions.from_env(
            dcc_name=_DCC_NAME,
            builtin_skills_dir=_BUILTIN_SKILLS_DIR,
            port=self.port,
            server_name=self.server_name,
            server_version=self.server_version,
            # Gateway kwargs
            gateway_port=self.gateway_port,
            registry_dir=self.registry_dir,
            dcc_version=self.dcc_version,
            scene=self.scene,
            enable_gateway_failover=_env.resolve_enable_gateway_failover(self.enable_gateway_failover),
            # Observability kwargs
            enable_file_logging=True,  # default
            enable_job_persistence=_env.resolve_job_storage(self.job_storage_path) is not None,
            enable_telemetry=True,  # default
            # Diagnostics kwargs (new in 0.17+)
            dcc_pid=self.dcc_pid,
            dcc_window_title=self.dcc_window_title,
            dcc_window_handle=self.dcc_window_handle,
            snapshot_provider=self.snapshot_provider,
            # Execution kwargs (new in 0.17+)
            dispatcher=dispatcher,
            execution_bridge=execution_bridge,
            **remote_kwargs,
        )


# ── server class ─────────────────────────────────────────────────────────────


class BlenderMcpServer(DccServerBase):
    """MCP server embedded inside Blender.

    Thin subclass of :class:`~dcc_mcp_core.server_base.DccServerBase`.
    All skill management, hot-reload, and gateway election logic is
    inherited.  This class adds only:

    - Blender built-in skills directory (``skills/``)
    - Blender version detection via ``bpy.app.version_string``
    - Progressive loading helpers: :meth:`discover_skills`, :meth:`loaded_skill_count`

    Multi-instance / gateway
    ------------------------
    Each Blender process binds an OS-assigned instance port and registers its
    exact endpoint with the stable local gateway.

    Progressive loading
    -------------------
    Skills can be discovered (metadata only, no Python import) and loaded
    on demand::

        server.discover_skills()             # fast: scan SKILL.md files
        server.load_skill("blender-scene")   # lazy: import scripts only now
        server.unload_skill("blender-scene") # unload to free memory

    Attributes:
        port: TCP port the server is listening on (updated after :meth:`start`).
    """

    def __init__(
        self,
        port: Optional[int] = None,
        extra_skill_paths: Optional[List[str]] = None,
        server_name: str = SERVER_NAME,
        server_version: str = SERVER_VERSION,
        gateway_port: Optional[int] = None,
        registry_dir: Optional[str] = None,
        dcc_version: Optional[str] = None,
        scene: Optional[str] = None,
        enable_gateway_failover: Optional[bool] = None,
        metrics_enabled: Optional[bool] = None,
        job_storage_path: Optional[str] = None,
        enable_workflows: Optional[bool] = None,
        dispatcher: Optional[Any] = None,
        execution_bridge: Optional[Any] = None,
        options: Optional[BlenderServerOptions] = None,
        *,
        main_thread_timeout_ms: Optional[int] = None,
        gateway_remote_host: Optional[str] = None,
        gateway_remote_port: Optional[int] = None,
    ) -> None:
        if options is not None and (gateway_remote_host is not None or gateway_remote_port is not None):
            raise ValueError("Pass remote gateway settings inside BlenderServerOptions when options is provided")
        if options is not None and main_thread_timeout_ms is not None:
            # ``main_thread_timeout_ms`` is a convenience keyword for the no-options
            # construction path. When ``options`` is supplied, the budget is read
            # only from ``options.main_thread_timeout_ms`` below; silently dropping
            # the keyword would make the caller's budget ineffective. Reject the
            # ambiguous combination instead, matching the gateway_remote_* contract.
            raise ValueError("Pass main_thread_timeout_ms inside BlenderServerOptions when options is provided")
        if options is None:
            options = BlenderServerOptions(
                port=port,
                extra_skill_paths=extra_skill_paths,
                server_name=server_name,
                server_version=server_version,
                gateway_port=gateway_port,
                registry_dir=registry_dir,
                dcc_version=dcc_version,
                scene=scene,
                enable_gateway_failover=enable_gateway_failover,
                metrics_enabled=metrics_enabled,
                job_storage_path=job_storage_path,
                enable_workflows=enable_workflows,
                dispatcher=dispatcher,
                execution_bridge=execution_bridge,
                main_thread_timeout_ms=main_thread_timeout_ms,
                gateway_remote_host=gateway_remote_host,
                gateway_remote_port=gateway_remote_port,
            )

        if options.dispatcher is None and options.execution_bridge is None:
            from .dispatcher import create_dispatcher

            try:
                # Tools that declare ``timeout_hint_secs: 0`` (as bundled import
                # tools do) fall back to this budget. Let operators raise it for
                # long-running main-thread work instead of a fixed 30 s cap.
                timeout_ms = _env.resolve_main_thread_timeout_ms(options.main_thread_timeout_ms)
                default_dispatcher = create_dispatcher(ui_mode=not self.is_background(), timeout_ms=timeout_ms)
            except Exception as exc:
                raise RuntimeError("Blender main-thread dispatcher initialization failed") from exc
            # Do not mutate caller-owned options, which may be reused for another server.
            options = replace(options, dispatcher=default_dispatcher)

        # The adapter-owned dispatcher is the object that holds the host timer
        # pump (``bpy.app.timers``). Core replaces the server's own dispatcher
        # reference with an inline bridge wrapper that exposes no
        # ``start()``/``start_pump()``, so keep the original here and drive it
        # from :meth:`start`. Without that pump, main-thread work is queued and
        # never drained and every ``affinity='main'`` call hangs.
        self._pump_dispatcher: Optional[Any] = options.dispatcher
        if options.execution_bridge is not None:
            bridge = options.execution_bridge
            host_dispatcher = bridge.resolve_host_dispatcher()
            # An explicit bridge is authoritative. Never pump or validate an
            # unrelated dispatcher supplied alongside it.
            candidate = bridge.dispatcher
            self._pump_dispatcher = candidate if callable(getattr(candidate, "start", None)) else None
            if host_dispatcher is not None and _host_dispatcher_from(options.dispatcher) is host_dispatcher:
                self._pump_dispatcher = options.dispatcher
        self._closed = False

        super().__init__(options=options.to_core_options())
        from dcc_mcp_blender._render_job_ops import resume_owned_workers, stop_owned_workers

        resume_owned_workers()
        self.register_quit_hook(stop_owned_workers)
        if not self._inprocess_executor_registered:
            raise RuntimeError("Blender main-thread in-process executor registration failed")

        self._extra_skill_paths: List[str] = list(options.extra_skill_paths or [])

        if _env.resolve_metrics_enabled(options.metrics_enabled):
            self._config.enable_prometheus = True
            logger.info("[%s] Prometheus /metrics endpoint enabled", _DCC_NAME)

        effective_job_path = _env.resolve_job_storage(options.job_storage_path)
        if effective_job_path:
            self._config.job_storage_path = effective_job_path
            logger.info("[%s] Job storage: %s", _DCC_NAME, effective_job_path)
        elif effective_job_path == "":
            self._config.job_storage_path = ""

        if _env.resolve_enable_workflows(options.enable_workflows):
            try:
                self._config.enable_workflows = True
                logger.info(
                    "[%s] Workflow engine enabled (workflows.run / .resume / .list_runs)",
                    _DCC_NAME,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("[%s] Could not enable workflows on inner config: %s", _DCC_NAME, exc)

        gateway_port_arg = options.gateway_port
        enable_gw = _env.resolve_enable_gateway_failover(options.enable_gateway_failover)
        if gateway_port_arg == 0 or (gateway_port_arg is None and not enable_gw):
            self._config.gateway_port = 0

        # Host dispatcher (if any) is owned by core's execution bridge; expose
        # it under a stable attribute so the readiness binder can schedule its
        # main-thread probe.  ``None`` in background / standalone mode.
        self._blender_dispatcher: Any = getattr(self, "_dcc_dispatcher", None)

        # ── Context snapshot + capability manifest ──────────────────────────
        self._snapshot_provider_impl: BlenderContextSnapshotProvider = BlenderContextSnapshotProvider()
        try:
            self.set_context_snapshot_provider(self._snapshot_provider_impl)
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] set_context_snapshot_provider failed: %s", _DCC_NAME, exc)

        self._capability_builder = _capability_manifest.BlenderCapabilityManifestBuilder(
            dcc_name=_DCC_NAME,
            skill_lister=self.list_skills,
            action_lister=getattr(self, "list_actions", None),
            is_loaded=self.is_skill_loaded,
            skill_info_lister=getattr(self, "get_skill_info", None),
        )

        # Populated by :meth:`register_builtin_actions`; ``None`` means the
        # surface was disabled by env var or the core call failed.
        self._project_tools: Optional[_project_tools.ProjectToolsIntegration] = None
        self._resources: Optional[_resources.BlenderResourceBinder] = None
        self._render_lifecycle: Optional[Any] = None

        # ── Runtime readiness probe (three-state) ───────────────────────────
        self._readiness_timeout_secs: Optional[int] = _readiness.resolve_readiness_timeout_secs(None)
        self.readiness: Optional[_readiness.ReadinessBinder] = _readiness.install_readiness(self)

        # ── Morphology-aware semantic recall (opt-in) ───────────────────────
        try:
            self._semantic: Optional[_semantic_index.BlenderSemanticIndex] = _semantic_index.build_semantic_index()
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] semantic index init failed: %s", _DCC_NAME, exc)
            self._semantic = None
        if self._semantic is not None:
            logger.info("[%s] semantic skill recall enabled (embedder=%s)", _DCC_NAME, self._semantic.embedder_kind)

    # ── Host mode ──────────────────────────────────────────────────────────────

    def is_background(self) -> bool:
        """Return whether Blender is running in background mode.

        ``BlenderMcpServer`` derives from ``DccServerBase`` rather than from
        ``HostAdapter``, so it does not inherit this from the host adapter even
        though ``__init__`` relies on it to choose a UI or standalone dispatcher.
        That call happens before ``super().__init__()``, so this must not depend
        on any state set there.
        """
        try:
            import bpy  # noqa: PLC0415
        except ImportError:
            # No Blender host: treat as non-interactive.
            return True
        return bool(getattr(bpy.app, "background", False))

    # ── Blender version detection ──────────────────────────────────────────────

    def _version_string(self) -> str:
        """Return the Blender version via ``bpy.app.version_string``."""
        try:
            import bpy  # noqa: PLC0415

            return bpy.app.version_string
        except ImportError:
            return "unknown"

    # ── Port property ──────────────────────────────────────────────────────────

    @property
    def port(self) -> int:
        """TCP port the server is listening on."""
        if self._handle is not None:
            try:
                return int(self._handle.port)
            except Exception:
                pass
        return int(self._options.port)

    # ── Skill search path helpers ──────────────────────────────────────────────

    def _collect_skill_paths(self) -> List[str]:
        """Collect and deduplicate existing skill paths.

        Delegates to :meth:`~dcc_mcp_core.server_base.DccServerBase.collect_skill_search_paths`
        with ``filter_existing=True`` so only directories that exist on disk are
        returned.  This prevents ``McpHttpServer.discover()`` from logging warnings
        about missing paths.
        """
        return self.collect_skill_search_paths(
            extra_paths=self._extra_skill_paths,
            filter_existing=True,
        )

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def start(self, *, install_atexit_hook: bool = True) -> "BlenderMcpServer":
        """Start the MCP HTTP server and the attached host dispatcher.

        Returns *self* for chaining.
        """
        if self._closed:
            raise RuntimeError("Blender server is closed; create a new instance")
        # Prefer the retained adapter dispatcher: it owns the host timer pump
        # that drains queued main-thread work. ``self._blender_dispatcher`` is
        # core's inline bridge wrapper, which exposes no ``start()``.
        pump_owner = getattr(self, "_pump_dispatcher", None) or self._blender_dispatcher
        try:
            if pump_owner is not None:
                start_fn = getattr(pump_owner, "start", None)
                if callable(start_fn):
                    start_fn()
            # Never advertise a GUI server before its native timer is installed.
            super().start(install_atexit_hook=install_atexit_hook)
            # Attach/sync render lifecycle only after super().start() assigns the real instance_id.
            self._attach_render_lifecycle()
            # Report scene / version / display_name once the server is up so the
            # gateway shows a human-readable label instead of a bare UUID.
            self.refresh_gateway_metadata()
        except Exception:
            try:
                self.stop()
            except Exception:
                logger.exception("[%s] Failed to clean up server startup", _DCC_NAME)
            raise
        return self

    def stop(self) -> None:
        """Detach MCP resource handlers, stop the HTTP server and the dispatcher."""
        self._closed = True
        if self.readiness is not None:
            self.readiness.invalidate()
        if self._render_lifecycle is not None:
            try:
                self._render_lifecycle.stop()
            except Exception as exc:  # noqa: BLE001
                logger.debug("[%s] render_lifecycle.stop failed: %s", _DCC_NAME, exc)
        if self._resources is not None:
            try:
                self._resources.unbind()
            except Exception as exc:  # noqa: BLE001
                logger.debug("[%s] resources.unbind failed: %s", _DCC_NAME, exc)

        pump_owner = getattr(self, "_pump_dispatcher", None) or self._blender_dispatcher
        try:
            super().stop()
        finally:
            if pump_owner is not None:
                stop_fn = getattr(pump_owner, "stop", None)
                if callable(stop_fn):
                    stop_fn()

    # ── Builtin action registration + core integrations ────────────────────────

    def register_builtin_actions(
        self,
        extra_skill_paths: Optional[List[str]] = None,
        include_bundled: bool = True,
        minimal_mode: Any = None,
    ) -> "BlenderMcpServer":
        """Discover skills and attach Blender-specific core integrations.

        Runs core's discovery first, then wires the optional adapter
        integrations (recipes/docs/introspect/feedback/capability manifest/
        project tools/resources).  Every integration degrades gracefully so a
        missing optional core API never breaks startup.
        """
        super().register_builtin_actions(
            extra_skill_paths=extra_skill_paths,
            include_bundled=include_bundled,
            minimal_mode=minimal_mode,
        )
        self._register_metadata_driven_tools(extra_skill_paths, include_bundled)
        self._register_introspect_tools()
        self._register_feedback_tool()
        self._register_capability_manifest_tool()
        self._attach_project_tools()
        self._attach_resources()
        return self

    def _register_metadata_driven_tools(
        self,
        extra_skill_paths: Optional[List[str]] = None,
        include_bundled: bool = True,
    ) -> None:
        """Register ``recipes__*`` and ``skill_refs__*`` via core metadata registration."""
        try:
            from dcc_mcp_core.metadata_registration import register_metadata_driven_tools  # noqa: PLC0415
        except ImportError as exc:
            logger.debug("[%s] metadata_driven_tools skipped (import): %s", _DCC_NAME, exc)
            return

        extra = list(extra_skill_paths) if extra_skill_paths else []
        paths = self.collect_skill_search_paths(
            extra_paths=extra + self._extra_skill_paths,
            include_bundled=include_bundled,
            filter_existing=True,
        )
        try:
            report = register_metadata_driven_tools(
                self._server,
                dcc_name=_DCC_NAME,
                extra_paths=paths,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] metadata_driven_tools registration failed: %s", _DCC_NAME, exc)
            return
        if not report.ok:
            logger.debug(
                "[%s] metadata_driven_tools: %d registered, %d skipped, %d failed",
                _DCC_NAME,
                report.registered_count,
                report.skipped_count,
                report.failed_count,
            )

    def _register_introspect_tools(self) -> None:
        """Register the shared core ``dcc_introspect__*`` tools."""
        try:
            from dcc_mcp_core import register_introspect_tools  # noqa: PLC0415

            register_introspect_tools(self._server, dcc_name=_DCC_NAME)
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] introspect tools registration failed: %s", _DCC_NAME, exc)

    def _register_feedback_tool(self) -> None:
        """Register the shared core ``dcc_feedback__report`` tool."""
        try:
            from dcc_mcp_core import register_feedback_tool  # noqa: PLC0415

            register_feedback_tool(self._server, dcc_name=_DCC_NAME)
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] feedback tool registration failed: %s", _DCC_NAME, exc)

    def _register_capability_manifest_tool(self) -> None:
        try:
            _capability_manifest.register_capability_mcp_tool(self, builder=self._capability_builder)
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] capability manifest MCP tool registration failed: %s", _DCC_NAME, exc)

    def _attach_project_tools(self) -> None:
        try:
            self._project_tools = _project_tools.attach_to_server(self)
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] project tools registration failed: %s", _DCC_NAME, exc)

    def refresh_gateway_metadata(self) -> bool:
        """Report the live Blender scene to the gateway registry.

        Calls :func:`~dcc_mcp_blender.context_snapshot.collect_gateway_metadata`
        and forwards ``scene`` / ``version`` / ``documents`` / ``display_name``
        to :meth:`dcc_mcp_core.server_base.DccServerBase.update_gateway_metadata`
        so gateway candidate lists show ``Blender 5.1.1 — shot_light.blend``
        instead of a bare UUID.

        Returns ``False`` (never raises) when the metadata could not be
        collected or an older core without ``update_gateway_metadata`` is
        installed.
        """
        try:
            metadata = collect_gateway_metadata(provider=self._snapshot_provider_impl)
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] gateway metadata collection failed: %s", _DCC_NAME, exc)
            return False

        if not any(metadata.values()):
            logger.debug("[%s] gateway metadata empty; skipping registry update", _DCC_NAME)
            return False

        try:
            return bool(self.update_gateway_metadata(**metadata))
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] update_gateway_metadata failed: %s", _DCC_NAME, exc)
            return False

    def _attach_resources(self) -> None:
        try:
            self._resources = _resources.install_resources(
                self,
                snapshot_provider=self._snapshot_provider_impl.collect,
            )
            if self._render_lifecycle is not None and self._resources is not None:
                attach_fn = getattr(self._render_lifecycle, "attach_resource_binder", None)
                if callable(attach_fn):
                    attach_fn(self._resources)
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] resources registration failed: %s", _DCC_NAME, exc)

    def _attach_render_lifecycle(self) -> None:
        try:
            from . import _render_lifecycle  # noqa: PLC0415

            instance_id = getattr(self, "instance_id", None)
            if not isinstance(instance_id, str) or not instance_id.strip():
                return
            current = self._render_lifecycle
            if current is not None and current.capability.instance_id == instance_id.strip():
                attach_fn = getattr(current, "attach_resource_binder", None)
                if callable(attach_fn) and self._resources is not None:
                    attach_fn(self._resources)
                return
            if current is not None:
                current.stop()
            self._render_lifecycle = _render_lifecycle.install_render_lifecycle(
                self,
                resource_binder=self._resources,
                instance_id=instance_id.strip(),
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("[%s] render_lifecycle registration failed: %s", _DCC_NAME, exc)

    # ── Readiness + capability manifest (programmatic access) ──────────────────

    def readiness_report(self) -> dict:
        """Return the current three-state readiness snapshot as a dict."""
        if self.readiness is None:
            return {"process": True, "dispatcher": False, "dcc": False}
        return self.readiness.report()

    def build_capability_manifest(self, *, loaded_only: bool = False) -> dict:
        """Return the compact Blender capability manifest as a dict."""
        records = self._capability_builder.build()
        if loaded_only:
            records = [r for r in records if r.loaded]
        instance_id = getattr(self, "instance_id", None)
        scene = getattr(self._config, "scene", None)
        version = getattr(self._config, "dcc_version", None)
        return _capability_manifest.build_manifest_payload(
            records,
            dcc_name=_DCC_NAME,
            dcc_version=version,
            scene=scene,
            instance_id=instance_id,
        )

    # ── Progressive skill loading ──────────────────────────────────────────────

    def discover_skills(
        self,
        extra_paths: Optional[List[str]] = None,
    ) -> int:
        """Scan skill directories and register tool metadata without importing scripts.

        This is the *discover* phase of progressive loading — only SKILL.md
        metadata is parsed; no Python skill scripts are imported yet.  Call
        :meth:`load_skill` to import a specific skill on demand.

        Args:
            extra_paths: Additional directories to scan beyond the configured paths.

        Returns:
            Number of newly discovered skills (0 if server is not running).
        """
        if self._handle is None:
            logger.warning("discover_skills called before server was started")
            return 0
        paths = self._collect_skill_paths()
        if extra_paths:
            paths = list(extra_paths) + paths
        count = self._server.discover(extra_paths=paths, dcc_name=_DCC_NAME)
        logger.debug("BlenderMcpServer: discovered %d new skill(s)", count)
        return count

    def load_skill(self, skill_name: str) -> bool:
        """Load a skill by name.

        Args:
            skill_name: Skill name as declared in ``SKILL.md`` (e.g. ``"blender-scene"``).

        Returns:
            ``True`` when the core server accepted the load request.
        """
        try:
            self._server.load_skill(skill_name)
        except Exception as exc:  # noqa: BLE001
            logger.debug("BlenderMcpServer: load_skill(%r) failed: %s", skill_name, exc)
            return False
        return True

    def unload_skill(self, skill_name: str) -> bool:
        """Unload a skill, removing its tools from the registry.

        Args:
            skill_name: Skill name to unload.

        Returns:
            ``True`` when the core server accepted the unload request.
        """
        try:
            self._server.unload_skill(skill_name)
        except Exception as exc:  # noqa: BLE001
            logger.debug("BlenderMcpServer: unload_skill(%r) failed: %s", skill_name, exc)
            return False
        return True

    def list_skills(self, status: Optional[str] = None) -> List[Dict[str, Any]]:  # type: ignore[override]
        """List all discovered skills with their load status.

        Args:
            status: Optional filter — ``"loaded"`` or ``"unloaded"``.

        Returns:
            List of dicts with skill status information, or ``[]`` if not running.
        """
        if self._handle is None:
            return []
        return list(self._server.list_skills(status=status))  # type: ignore[arg-type]

    def search_skills(  # type: ignore[override]
        self,
        query: Optional[str] = None,
        tags: Optional[List[str]] = None,
        dcc: Optional[str] = None,
        scope: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Search for skills matching the given criteria.

        Args:
            query: Free-text query matched against skill name/description.
            tags: Required tags (skill must have all).
            dcc: DCC filter (defaults to ``"blender"``).
            scope: Optional skill scope filter (``"system"``, ``"project"``, etc.).
            limit: Optional maximum number of results.

        Returns:
            List of matching skill metadata dicts, or ``[]`` if not running.
        """
        if self._handle is None:
            return []
        try:
            base = list(
                self._server.search_skills(
                    query=query,
                    tags=tags or [],
                    dcc=dcc or _DCC_NAME,
                    scope=scope,
                    limit=limit,
                )
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("BlenderMcpServer: search_skills failed: %s", exc)
            return []

        # Opt-in semantic augmentation: append morphology recalls after the
        # canonical BM25 results. Base ordering is preserved (promote, never
        # demote); vector-only hits are appended.
        if self._semantic is not None and query:
            try:
                # Semantic recall must preserve the public search limit.
                return self._semantic.augment(base, query, self.list_skills(), limit=limit)
            except Exception as exc:  # noqa: BLE001
                logger.debug("BlenderMcpServer: semantic augment failed: %s", exc)
        return base

    def find_skills(
        self,
        query: Optional[str] = None,
        tags: Optional[List[str]] = None,
        dcc: Optional[str] = None,
        scope: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Backward-compatible alias for :meth:`search_skills`."""
        return self.search_skills(query=query, tags=tags, dcc=dcc, scope=scope, limit=limit)

    def is_skill_loaded(self, skill_name: str) -> bool:  # type: ignore[override]
        """Return ``True`` if the named skill is currently loaded."""
        if self._handle is None:
            return False
        return self._server.is_loaded(skill_name)

    def loaded_skill_count(self) -> int:
        """Return the number of currently loaded skills."""
        if self._handle is None:
            return 0
        return self._server.loaded_count()


# ── module-level singleton helpers ────────────────────────────────────────────


def _require_blender_main_thread() -> None:
    # The public import gate already imports bpy in a real Blender host. Avoid
    # touching native bpy state or installing a timer merely to check affinity.
    if "bpy" in sys.modules and threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Blender server creation and teardown require Blender's main thread")


_server_manager = _ServerLeaseManager(_require_blender_main_thread)


def start_server(
    port: Optional[int] = None,
    extra_skill_paths: Optional[List[str]] = None,
    register_builtins: bool = True,
    include_bundled: bool = True,
    enable_hot_reload: bool = False,
    gateway_port: Optional[int] = None,
    registry_dir: Optional[str] = None,
    dcc_version: Optional[str] = None,
    scene: Optional[str] = None,
    enable_gateway_failover: Optional[bool] = None,
    metrics_enabled: Optional[bool] = None,
    job_storage_path: Optional[str] = None,
    enable_workflows: Optional[bool] = None,
    dispatcher: Optional[Any] = None,
    execution_bridge: Optional[Any] = None,
    *,
    main_thread_timeout_ms: Optional[int] = None,
    gateway_remote_host: Optional[str] = None,
    gateway_remote_port: Optional[int] = None,
) -> BlenderMcpServer:
    """Start the Blender MCP server (creates a process-level singleton).

    The first call creates and starts the server.  Subsequent calls return the
    existing instance without restarting it.

    Multi-instance support (gateway mode)
    --------------------------------------
    Every instance uses an OS-assigned port and registers with the gateway.

    Args:
        port: Explicit TCP port, or ``None`` to let core resolve the environment/default.
        extra_skill_paths: Additional skill directories beyond built-ins.
        register_builtins: If ``True``, discover and load all skills.
        include_bundled: Include dcc-mcp-core bundled skills.
        enable_hot_reload: Enable skill hot-reload on file changes.
        gateway_port: Gateway competition port.
        registry_dir: Shared registry directory.
        dcc_version: Blender version for gateway registry.
        scene: Currently open scene file path for the gateway registry.
        enable_gateway_failover: Enable automatic gateway failover.
        metrics_enabled: Force Prometheus ``/metrics`` (``None`` = env ``DCC_MCP_BLENDER_METRICS``).
        job_storage_path: SQLite job DB path (``None`` = env / default).
        enable_workflows: Enable workflow MCP tools (``None`` = env).
        dispatcher: Optional host dispatcher for main-thread execution.
        execution_bridge: Optional execution bridge supplied by dcc-mcp-core.
        main_thread_timeout_ms: Timeout budget (ms) for the default main-thread
            dispatcher; ``None`` uses ``DCC_MCP_BLENDER_MAIN_THREAD_TIMEOUT_MS``
            or the 30 s default. Ignored when ``dispatcher``/``execution_bridge`` is supplied.
        gateway_remote_host: Embedded gateway's second listener bind address (``None`` = Core default/env).
        gateway_remote_port: Embedded second listener port (``0`` disables it; ``None`` = Core default/env).

    Returns:
        The running :class:`BlenderMcpServer` instance.
    """
    return _obtain_server(locals(), lease=False, wait_timeout=5.0)


def acquire_server(*args: Any, wait_timeout: float = 5.0, **kwargs: Any) -> BlenderServerLease:
    """Acquire the singleton using the same arguments as :func:`start_server`.

    The creation winner owns the server. Reusers borrow it and must release
    their own handles. Options configure creation only; an existing server is
    reused with legacy start semantics (explicit remote reconfiguration still
    fails). Worker waits are bounded; Blender's main thread never blocks on a
    lifecycle transition. Only the main thread may create or stop a real host.

    A pending owner must be retained by a broker independent of any view and
    retried on its host-main-thread tick when ``shutdown_ready`` is true.
    No finalizer, worker callback, or automatic timer performs this cleanup.
    """
    bound = inspect.signature(start_server).bind(*args, **kwargs)
    bound.apply_defaults()
    return _obtain_server(dict(bound.arguments), lease=True, wait_timeout=wait_timeout)


def _obtain_server(arguments: Dict[str, Any], *, lease: bool, wait_timeout: float) -> Any:
    options = dict(arguments)
    register_builtins = options.pop("register_builtins")
    include_bundled = options.pop("include_bundled")
    enable_hot_reload = options.pop("enable_hot_reload")

    def create() -> BlenderMcpServer:
        return BlenderMcpServer(**options)

    def start(server: BlenderMcpServer) -> None:
        if register_builtins:
            server.register_builtin_actions(include_bundled=include_bundled)
        if enable_hot_reload:
            server.enable_hot_reload()
        server.start()

    return _server_manager.obtain(
        create,
        start,
        lease=lease,
        wait_timeout=wait_timeout,
        remote_requested=options["gateway_remote_host"] is not None or options["gateway_remote_port"] is not None,
    )


def stop_server() -> None:
    """Force-stop the singleton, revoking every owner and borrow lease.

    Failed cleanup retains the exact instance for a later ``stop_server``
    retry; it cannot be replaced merely because its HTTP listener has stopped.
    """
    _server_manager.stop()


def get_current_instance_id() -> Optional[str]:
    """Snapshot this package's ready, registered Blender UUID without taking a lease."""
    snapshot = getattr(factory, "snapshot_instance_id", None)
    if snapshot is None:  # Older supported Core wheels have no snapshot contract.
        return None
    return _server_manager.snapshot_instance_id(snapshot)


def get_server() -> Optional[BlenderMcpServer]:
    """Return only the ready singleton; lifecycle transitions return ``None``."""
    return _server_manager.get_server()
