"""Scoped render lifecycle callbacks and authoritative receipt reconciliation.

Connects Blender's native ``bpy.app.handlers.render_*`` callbacks to the Core
scoped lifecycle contract (``dcc-mcp-core`` PR #3187) using the persistent
handler lifecycle established in ``_resources.py`` (PR #466).

Design constraints:
- No new event bus, polling renderer, global observer, or scheduler.
- Reuses ``_resources._bpy`` / ``_resources._default_event_remover`` and
  ``_render_worker_receipt`` helpers.
- Opt-in per adapter / operation so existing startup and ``DEFAULT_SCENE_HANDLERS``
  behavior stays unchanged.
- Compatible with Python 3.7+.
"""

from __future__ import annotations

import collections
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Deque, Dict, List, Optional, Set, Tuple

from . import _render_worker_receipt, _resources

logger = logging.getLogger(__name__)

#: Blender native render lifecycle handlers in emission order.
DEFAULT_RENDER_HANDLERS: Tuple[str, ...] = (
    "render_init",
    "render_pre",
    "render_write",
    "render_complete",
    "render_cancel",
)

#: Mapping from Blender native render handler name to Core ``task.*`` event type.
RENDER_EVENT_MAP: Dict[str, str] = {
    "render_init": "task.started",
    "render_pre": "task.progress",
    "render_write": "task.progress",
    "render_complete": "task.completed",
    "render_cancel": "task.cancelled",
}

_TERMINAL_STATES = _render_worker_receipt.STATES - {"running"}


def _is_hex_sha256(value: str) -> bool:
    if len(value) != 64:
        return False
    for ch in value:
        if ch not in "0123456789abcdefABCDEF":
            return False
    return True


@dataclass(frozen=True)
class OperationIdentity:
    """Immutable identity binding lifecycle events to a real render operation."""

    instance_id: str
    operation_id: str
    request_sha256: str
    scene_epoch: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "instance_id", str(self.instance_id))
        object.__setattr__(self, "operation_id", str(self.operation_id))
        object.__setattr__(self, "request_sha256", str(self.request_sha256).lower())
        object.__setattr__(self, "scene_epoch", int(self.scene_epoch))

    def with_scene_epoch(self, scene_epoch: int) -> "OperationIdentity":
        return OperationIdentity(
            instance_id=self.instance_id,
            operation_id=self.operation_id,
            request_sha256=self.request_sha256,
            scene_epoch=scene_epoch,
        )

    def resource_key(self) -> str:
        return "{}/{}".format(self.instance_id, self.operation_id)

    def is_valid(self) -> bool:
        return (
            bool(self.instance_id.strip())
            and bool(self.operation_id.strip())
            and _is_hex_sha256(self.request_sha256)
            and self.scene_epoch >= 0
        )

    def as_tuple(self) -> Tuple[str, str, str, int]:
        return (self.instance_id, self.operation_id, self.request_sha256, self.scene_epoch)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "operation_id": self.operation_id,
            "request_sha256": self.request_sha256,
            "scene_epoch": self.scene_epoch,
        }


class LifecycleCapability:
    """Instance-scoped lifecycle event capability descriptor."""

    def __init__(
        self,
        *,
        instance_id: str,
        source: str,
        event_types: Tuple[str, ...],
        authoritative_receipt_supported: bool,
        progress_only: bool,
        receipt_format: Optional[str] = None,
        note: Optional[str] = None,
    ) -> None:
        self.instance_id = str(instance_id)
        self.source = str(source)
        self.event_types = tuple(event_types)
        self.authoritative_receipt_supported = bool(authoritative_receipt_supported)
        self.progress_only = bool(progress_only)
        self.receipt_format = receipt_format
        self.note = note

    @classmethod
    def authoritative(
        cls,
        instance_id: str,
        source: str = "blender_owned_worker",
        receipt_format: str = "worker-status.json",
    ) -> "LifecycleCapability":
        return cls(
            instance_id=instance_id,
            source=source,
            event_types=(
                "task.started",
                "task.progress",
                "task.completed",
                "task.failed",
                "task.cancelled",
            ),
            authoritative_receipt_supported=True,
            progress_only=False,
            receipt_format=receipt_format,
        )

    @classmethod
    def progress_only_capability(
        cls,
        instance_id: str,
        source: str = "blender_memory_job",
        note: str = "start_render_job stores status only in process memory",
    ) -> "LifecycleCapability":
        return cls(
            instance_id=instance_id,
            source=source,
            event_types=("task.started", "task.progress"),
            authoritative_receipt_supported=False,
            progress_only=True,
            receipt_format=None,
            note=note,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "source": self.source,
            "event_types": list(self.event_types),
            "authoritative_receipt_supported": self.authoritative_receipt_supported,
            "progress_only": self.progress_only,
            "receipt_format": self.receipt_format,
            "note": self.note,
        }


class AuthoritativeReceipt:
    """Durable operation receipt parsed from ``worker-status.json``."""

    def __init__(
        self,
        *,
        identity: OperationIdentity,
        status: str,
        process_observed: bool,
        output_verified: bool = False,
        artifact_path: Optional[str] = None,
        error: Optional[str] = None,
    ) -> None:
        self.identity = identity
        self.status = str(status).strip().lower()
        self.process_observed = bool(process_observed)
        self.output_verified = bool(output_verified)
        self.artifact_path = artifact_path
        self.error = error

    @classmethod
    def from_worker_status_json(
        cls,
        instance_id: str,
        scene_epoch: int,
        raw: Dict[str, Any],
        *,
        process_observed: bool,
        output_verified: bool = False,
    ) -> Optional["AuthoritativeReceipt"]:
        if not isinstance(raw, dict):
            return None
        job_id = raw.get("job_id")
        status = raw.get("status")
        request_sha256 = raw.get("request_sha256")
        if not isinstance(job_id, str) or not job_id.strip():
            return None
        if not isinstance(status, str) or status.strip().lower() not in _render_worker_receipt.STATES:
            return None
        if not isinstance(request_sha256, str) or not request_sha256.strip():
            return None
        artifact_path = raw.get("artifact_path") or raw.get("output_path")
        if artifact_path is not None and not isinstance(artifact_path, str):
            artifact_path = None
        error = raw.get("error")
        if error is not None and not isinstance(error, str):
            error = None
        return cls(
            identity=OperationIdentity(
                instance_id=instance_id,
                operation_id=job_id.strip(),
                request_sha256=request_sha256.strip(),
                scene_epoch=scene_epoch,
            ),
            status=status.strip().lower(),
            process_observed=process_observed,
            output_verified=output_verified,
            artifact_path=artifact_path,
            error=error,
        )

    @classmethod
    def from_worker_directory(
        cls,
        instance_id: str,
        scene_epoch: int,
        job_directory: Any,
        job_id: str,
        kind: str,
        *,
        process_observed: bool,
        output_verified: bool = False,
    ) -> Optional["AuthoritativeReceipt"]:
        """Load and hash-verify ``worker-status.json`` using existing receipt helpers."""
        try:
            raw = _render_worker_receipt.read_worker_status(job_directory, job_id, kind)
        except Exception as exc:  # noqa: BLE001
            logger.debug("render_lifecycle: failed to read worker receipt: %s", exc)
            return None
        return cls.from_worker_status_json(
            instance_id,
            scene_epoch,
            raw,
            process_observed=process_observed,
            output_verified=output_verified,
        )


def _install_persistent_render_handlers(
    callback: Callable[[str], None],
    handlers: Tuple[str, ...] = DEFAULT_RENDER_HANDLERS,
) -> List[Callable]:
    """Append persistent-wrapped callbacks to ``bpy.app.handlers.render_*``."""
    bpy = _resources._bpy()
    if bpy is None:
        return []
    persistent = getattr(bpy.app.handlers, "persistent", None)
    installed: List[Callable] = []
    for name in handlers:
        handler_list = getattr(bpy.app.handlers, name, None)
        if handler_list is None:
            continue

        def _wrapper(*_args: Any, _name: str = name, _cb: Callable[[str], None] = callback) -> None:
            _cb(_name)

        registered = persistent(_wrapper) if callable(persistent) else _wrapper
        setattr(registered, "_dcc_handler_name", name)
        try:
            handler_list.append(registered)
        except Exception as exc:  # noqa: BLE001
            logger.debug("render_lifecycle: handler append(%s) refused: %s", name, exc)
            continue
        installed.append(registered)
    return installed


class ScopedLifecycleSubscription:
    """Authorized subscription bound to one ``(instance_id, operation_id, scene_epoch)``."""

    def __init__(
        self,
        *,
        subscription_id: str,
        identity: OperationIdentity,
        binder: "RenderLifecycleBinder",
        buffer_size: int = 64,
    ) -> None:
        self.id = subscription_id
        self.identity = identity
        self._binder = binder
        self._buffer_size = max(1, int(buffer_size))
        self._queue: Deque[Dict[str, Any]] = collections.deque(maxlen=self._buffer_size)
        self._lock = threading.Lock()
        self._paused = False
        self._revoked = False
        self.dropped_count = 0

    @property
    def is_active(self) -> bool:
        return not self._revoked and self._binder._is_subscription_active(self.id)

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    def _deliver(self, event: Dict[str, Any]) -> bool:
        """Deliver one event using drop-oldest semantics when buffer is full.

        Returns ``True`` if an older buffered event was evicted.
        """
        if not self.is_active:
            return False
        if not self._matches_identity(event):
            return False
        with self._lock:
            evicted = len(self._queue) >= self._buffer_size
            if evicted:
                self.dropped_count += 1
            self._queue.append(event)
            return evicted

    def _matches_identity(self, event: Dict[str, Any]) -> bool:
        return (
            event.get("instance_id") == self.identity.instance_id
            and event.get("operation_id") == self.identity.operation_id
            and event.get("request_sha256") == self.identity.request_sha256
            and event.get("scene_epoch") == self.identity.scene_epoch
        )

    def try_recv(self) -> Optional[Dict[str, Any]]:
        if not self.is_active:
            return None
        high_water = self._binder._high_water_for(self.identity)
        with self._lock:
            if self._paused:
                return None
            while self._queue:
                event = self._queue.popleft()
                event_epoch = event.get("scene_epoch")
                if isinstance(event_epoch, int) and event_epoch < high_water:
                    continue
                return event
            return None

    def reconcile_with(
        self,
        read_receipt: Callable[[OperationIdentity], Optional[AuthoritativeReceipt]],
    ) -> Dict[str, Any]:
        if not self.is_active:
            return {"outcome": "indeterminate", "reason": "subscription_revoked"}
        receipt = read_receipt(self.identity)
        return self._binder.reconcile(self.identity, receipt, subscription_id=self.id)

    def revoke(self) -> None:
        if self._revoked:
            return
        self._revoked = True
        self._binder.revoke_subscription(self.id)


class RenderLifecycleBinder:
    """Binds native Blender render callbacks to scoped lifecycle receipts.

    Mirrors ``ScopedEventBridge`` from ``dcc-mcp-core`` PR #3187 without
    introducing a new event bus, polling loop, or global observer.
    """

    def __init__(
        self,
        capability: LifecycleCapability,
        *,
        event_bus: Any = None,
        resource_binder: Any = None,
        event_installer: Optional[Callable[[Callable[[str], None], Tuple[str, ...]], List[Callable]]] = None,
        event_remover: Optional[Callable[[List[Callable]], None]] = None,
        handlers: Tuple[str, ...] = DEFAULT_RENDER_HANDLERS,
    ) -> None:
        self.capability = capability
        self._event_bus = event_bus
        self._resource_binder = resource_binder
        self._event_installer = event_installer or _install_persistent_render_handlers
        self._event_remover = event_remover or _resources._default_event_remover
        self._handlers = tuple(handlers)

        self._lock = threading.Lock()
        self._subscriptions: Dict[str, ScopedLifecycleSubscription] = {}
        self._applied_terminals: Set[OperationIdentity] = set()
        self._subscription_applied_terminals: Dict[str, Set[OperationIdentity]] = {}
        self._high_water_epochs: Dict[Tuple[str, str], int] = {}
        self._current_scene_epoch = 0
        self._installed_handles: List[Callable] = []
        self._active_identity: Optional[OperationIdentity] = None

        self._events_published = 0
        self._events_dropped = 0
        self._stale_events_rejected = 0
        self._reconciliations = 0
        self._duplicates_ignored = 0
        self._indeterminate_count = 0

        if self._resource_binder is not None:
            register_fn = getattr(self._resource_binder, "register_scene_load_callback", None)
            if callable(register_fn):
                register_fn(self._on_scene_load_epoch)
            initial_epoch = getattr(self._resource_binder, "scene_epoch", 0)
            if isinstance(initial_epoch, int) and initial_epoch > 0:
                self._current_scene_epoch = initial_epoch

    def active_subscription_count(self) -> int:
        with self._lock:
            return len(self._subscriptions)

    def installed_callback_handles(self) -> List[Callable]:
        with self._lock:
            return list(self._installed_handles)

    def authorize_subscription(
        self,
        caller_instance_id: str,
        identity: OperationIdentity,
        *,
        authorized: bool,
        buffer_size: int = 64,
    ) -> ScopedLifecycleSubscription:
        if not authorized or caller_instance_id != self.capability.instance_id:
            raise PermissionError("caller is not authorized for this instance scope")
        if not identity.is_valid() or identity.instance_id != self.capability.instance_id:
            raise ValueError("operation identity is invalid or does not match the scoped instance")

        sub_id = uuid.uuid4().hex
        sub = ScopedLifecycleSubscription(
            subscription_id=sub_id,
            identity=identity,
            binder=self,
            buffer_size=buffer_size,
        )
        with self._lock:
            self._subscriptions[sub_id] = sub
        return sub

    def bind_render_events(self, identity: OperationIdentity) -> List[Callable]:
        """Install persistent ``render_*`` handlers for *identity*. Idempotent."""
        if not identity.is_valid() or identity.instance_id != self.capability.instance_id:
            raise ValueError("operation identity is invalid or does not match the scoped instance")
        with self._lock:
            self._active_identity = identity
            if self._installed_handles:
                return list(self._installed_handles)
        handles = self._event_installer(self._on_native_render_event, self._handlers)
        with self._lock:
            self._installed_handles = list(handles)
            return list(self._installed_handles)

    def publish_lifecycle(
        self,
        identity: OperationIdentity,
        event_type: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        if not identity.is_valid() or identity.instance_id != self.capability.instance_id:
            raise ValueError("operation identity is invalid or does not match the scoped instance")
        if not str(event_type).strip():
            raise ValueError("lifecycle event type is empty")

        op_key = (identity.instance_id, identity.operation_id)
        with self._lock:
            high_water = max(self._current_scene_epoch, self._high_water_epochs.get(op_key, 0))
            if identity.scene_epoch < high_water:
                self._stale_events_rejected += 1
                return None

        event: Dict[str, Any] = dict(payload or {})
        event["event_type"] = str(event_type)
        event["resource_key"] = identity.resource_key()
        event["instance_id"] = identity.instance_id
        event["operation_id"] = identity.operation_id
        event["request_sha256"] = identity.request_sha256
        event["scene_epoch"] = identity.scene_epoch
        event["timestamp"] = time.monotonic()

        with self._lock:
            self._events_published += 1
            subs = list(self._subscriptions.values())
            event_bus = self._event_bus

        if event_bus is not None:
            publish_fn = getattr(event_bus, "publish", None)
            if callable(publish_fn):
                try:
                    publish_fn(event["event_type"], **event)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("render_lifecycle: event_bus.publish failed: %s", exc)

        dropped = 0
        for sub in subs:
            if sub._deliver(event):
                dropped += 1
        if dropped:
            with self._lock:
                self._events_dropped += dropped
        return event

    def advance_scene_epoch(self, instance_id: str, operation_id: str, new_epoch: int) -> None:
        key = (str(instance_id), str(operation_id))
        with self._lock:
            current = self._high_water_epochs.get(key, 0)
            if new_epoch > current:
                self._high_water_epochs[key] = int(new_epoch)

    def attach_resource_binder(self, resource_binder: Any) -> None:
        """Attach or swap the ``BlenderResourceBinder`` driving ``load_post`` epoch bumps."""
        with self._lock:
            old_binder = self._resource_binder
            if old_binder is resource_binder:
                return
            self._resource_binder = resource_binder
        if old_binder is not None:
            unregister_fn = getattr(old_binder, "unregister_scene_load_callback", None)
            if callable(unregister_fn):
                unregister_fn(self._on_scene_load_epoch)
        if resource_binder is not None:
            register_fn = getattr(resource_binder, "register_scene_load_callback", None)
            if callable(register_fn):
                register_fn(self._on_scene_load_epoch)
            initial_epoch = getattr(resource_binder, "scene_epoch", 0)
            if isinstance(initial_epoch, int) and initial_epoch > 0:
                self.advance_all_scene_epochs(initial_epoch)

    def advance_all_scene_epochs(self, new_epoch: int) -> int:
        """Advance the binder-wide high-water scene epoch after a scene switch or reopen."""
        with self._lock:
            target = max(self._current_scene_epoch, int(new_epoch))
            self._current_scene_epoch = target
            for key, current in list(self._high_water_epochs.items()):
                if target > current:
                    self._high_water_epochs[key] = target
            return self._current_scene_epoch

    def reconcile(
        self,
        expected: OperationIdentity,
        receipt: Optional[AuthoritativeReceipt],
        *,
        subscription_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Reconcile an operation against its authoritative receipt."""
        with self._lock:
            self._reconciliations += 1

        if not expected.is_valid() or expected.instance_id != self.capability.instance_id:
            return self._indeterminate("invalid_expected_identity")
        if not self.capability.authoritative_receipt_supported or self.capability.progress_only:
            return self._indeterminate("progress_only_source")
        if receipt is None:
            return self._indeterminate("missing_authoritative_receipt")
        if (
            receipt.identity.instance_id != expected.instance_id
            or receipt.identity.operation_id != expected.operation_id
        ):
            return self._indeterminate("operation_identity_mismatch")
        if receipt.identity.request_sha256 != expected.request_sha256:
            return self._indeterminate("request_sha256_mismatch")

        op_key = (expected.instance_id, expected.operation_id)
        with self._lock:
            high_water = max(self._current_scene_epoch, self._high_water_epochs.get(op_key, 0))
            if expected.scene_epoch < high_water or receipt.identity.scene_epoch != expected.scene_epoch:
                self._indeterminate_count += 1
                return {"outcome": "indeterminate", "reason": "stale_scene_epoch"}

            if receipt.status == "running":
                if receipt.process_observed:
                    return {"outcome": "in_progress", "state": "running"}
                self._indeterminate_count += 1
                return {"outcome": "indeterminate", "reason": "running_without_observed_process"}

            if receipt.status in _TERMINAL_STATES:
                if receipt.status == "completed" and not receipt.output_verified:
                    self._indeterminate_count += 1
                    return {"outcome": "indeterminate", "reason": "output_unverified"}
                self._high_water_epochs[op_key] = max(expected.scene_epoch, high_water)
                if subscription_id is not None:
                    applied = self._subscription_applied_terminals.setdefault(subscription_id, set())
                else:
                    applied = self._applied_terminals
                if expected in applied:
                    self._duplicates_ignored += 1
                    return {"outcome": "duplicate_ignored"}
                applied.add(expected)
                return {
                    "outcome": "terminal",
                    "state": receipt.status,
                    "receipt": receipt,
                }

        return self._indeterminate("unknown_receipt_status")

    def revoke_subscription(self, subscription_id: str) -> bool:
        handles_to_remove: List[Callable] = []
        with self._lock:
            removed = self._subscriptions.pop(subscription_id, None) is not None
            self._subscription_applied_terminals.pop(subscription_id, None)
            if removed and not self._subscriptions:
                handles_to_remove = list(self._installed_handles)
                self._installed_handles = []
                self._active_identity = None
        if handles_to_remove:
            try:
                self._event_remover(handles_to_remove)
            except Exception as exc:  # noqa: BLE001
                logger.debug("render_lifecycle: event remover raised on revoke: %s", exc)
        return removed

    def stop(self) -> None:
        """Revoke all subscriptions and remove only adapter-owned callbacks."""
        with self._lock:
            self._subscriptions.clear()
            self._subscription_applied_terminals.clear()
            handles = list(self._installed_handles)
            self._installed_handles = []
            self._active_identity = None
            resource_binder = self._resource_binder
        if resource_binder is not None:
            unregister_fn = getattr(resource_binder, "unregister_scene_load_callback", None)
            if callable(unregister_fn):
                unregister_fn(self._on_scene_load_epoch)
        if handles:
            try:
                self._event_remover(handles)
            except Exception as exc:  # noqa: BLE001
                logger.debug("render_lifecycle: event remover raised: %s", exc)

    def metrics(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "instance_id": self.capability.instance_id,
                "source": self.capability.source,
                "authoritative_receipt_supported": self.capability.authoritative_receipt_supported,
                "progress_only": self.capability.progress_only,
                "event_bus_attached": self._event_bus is not None,
                "active_subscriptions": len(self._subscriptions),
                "installed_callbacks": len(self._installed_handles),
                "events_published": self._events_published,
                "events_dropped": self._events_dropped,
                "stale_events_rejected": self._stale_events_rejected,
                "reconciliations": self._reconciliations,
                "duplicates_ignored": self._duplicates_ignored,
                "indeterminate_count": self._indeterminate_count,
                "current_scene_epoch": self._current_scene_epoch,
                "high_water_epochs": dict(self._high_water_epochs),
            }

    # ── Internals ───────────────────────────────────────────────────────

    def _high_water_for(self, identity: OperationIdentity) -> int:
        op_key = (identity.instance_id, identity.operation_id)
        with self._lock:
            return max(self._current_scene_epoch, self._high_water_epochs.get(op_key, 0))

    def _on_scene_load_epoch(self, new_epoch: int) -> None:
        self.advance_all_scene_epochs(new_epoch)

    def _is_subscription_active(self, subscription_id: str) -> bool:
        with self._lock:
            return subscription_id in self._subscriptions

    def _indeterminate(self, reason: str) -> Dict[str, Any]:
        with self._lock:
            self._indeterminate_count += 1
        return {"outcome": "indeterminate", "reason": reason}

    def _on_native_render_event(self, handler_name: str) -> None:
        with self._lock:
            identity = self._active_identity
        if identity is None:
            return
        event_type = RENDER_EVENT_MAP.get(handler_name)
        if not event_type:
            return
        self.publish_lifecycle(identity, event_type, {"detail": handler_name})
        if handler_name in ("render_complete", "render_cancel"):
            with self._lock:
                if self._active_identity == identity:
                    self._active_identity = None


def install_render_lifecycle(
    server: Any,
    *,
    resource_binder: Any = None,
    instance_id: Optional[str] = None,
) -> Optional[RenderLifecycleBinder]:
    """Attach a :class:`RenderLifecycleBinder` to *server*'s Core ``event_bus`` boundary.

    Returns ``None`` if no real registered ``instance_id`` is available so the
    adapter never silently degrades to a shared literal scope.
    """
    resolved_instance = instance_id if instance_id is not None else getattr(server, "instance_id", None)
    if not isinstance(resolved_instance, str) or not resolved_instance.strip():
        logger.debug("render_lifecycle: skipped attach because server instance_id is unavailable")
        return None
    inner = getattr(server, "_server", None)
    event_bus = None
    if inner is not None:
        eb_getter = getattr(inner, "event_bus", None)
        if callable(eb_getter):
            try:
                event_bus = eb_getter()
            except Exception as exc:  # noqa: BLE001
                logger.debug("render_lifecycle: event_bus() unavailable: %s", exc)
    return RenderLifecycleBinder(
        LifecycleCapability.authoritative(resolved_instance.strip()),
        event_bus=event_bus,
        resource_binder=resource_binder,
    )
