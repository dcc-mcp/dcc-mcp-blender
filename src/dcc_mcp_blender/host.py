"""Blender host adapter for dcc-mcp-core main-thread dispatch."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Optional

from dcc_mcp_core import AdaptivePumpPolicy, HostUiDispatcherBase
from dcc_mcp_core.host import BlockingDispatcher, HostAdapter, QueueDispatcher

TickFn = Callable[[], Optional[float]]


@dataclass
class BlenderTimerPumpStats:
    """Runtime counters for the Blender timer pump."""

    ticks: int = 0
    overrun_cycles: int = 0
    last_tick_ms: float = 0.0


class BlenderTimerPump:
    """Small adapter around ``bpy.app.timers``.

    Core owns dispatcher queue semantics. This class owns only Blender's timer
    primitive so future core pump abstractions can replace it cleanly.
    """

    def __init__(self, budget_ms: float = 200.0) -> None:
        if budget_ms <= 0:
            raise ValueError("budget_ms must be > 0")
        self.budget_ms = float(budget_ms)
        self.stats = BlenderTimerPumpStats()
        self._tick_fn: Optional[TickFn] = None
        self._registered_fn: Optional[TickFn] = None
        self._tick_thread_ident: Optional[int] = None
        self._owner_thread_ident = threading.get_ident()
        self._generation = 0

    @property
    def tick_thread_ident(self) -> Optional[int]:
        """Thread id of the most recent Blender timer callback."""
        return self._tick_thread_ident

    @property
    def is_installed(self) -> bool:
        """Return whether a timer callback is currently registered."""
        return self._registered_fn is not None

    def verify_installed(self) -> bool:
        """Check with Blender's timer API whether the callback is still registered.

        After ``bpy.ops.wm.read_factory_settings(use_empty=True)`` Blender wipes all
        registered timers without notifying our Python objects.  This method queries
        ``bpy.app.timers.is_registered`` directly so health checks can distinguish
        "port open but dispatcher dead" from fully functional.
        """
        self._require_owner_thread()
        tick_fn = self._registered_fn
        if tick_fn is None:
            return False
        import bpy

        if bpy.app.timers.is_registered(tick_fn):
            return True
        self._invalidate()
        return False

    def install(self, tick_fn: TickFn) -> None:
        """Register ``tick_fn`` with Blender's timer API."""
        self._require_owner_thread()
        if self._registered_fn is not None:
            self._tick_fn = tick_fn
            return

        import bpy

        self._generation += 1
        generation = self._generation
        self._tick_fn = tick_fn

        def _tick_wrapper() -> Optional[float]:
            if generation != self._generation or self._registered_fn is not _tick_wrapper:
                return None
            self._require_owner_thread()
            self._tick_thread_ident = threading.get_ident()
            start = time.monotonic()
            try:
                if self._tick_fn is None:
                    return None
                return self._tick_fn()
            finally:
                elapsed_ms = (time.monotonic() - start) * 1000.0
                self.stats.ticks += 1
                self.stats.last_tick_ms = elapsed_ms
                if elapsed_ms > self.budget_ms:
                    self.stats.overrun_cycles += 1

        try:
            bpy.app.timers.register(_tick_wrapper, first_interval=0.0, persistent=True)
        except Exception:
            self._invalidate()
            raise
        self._registered_fn = _tick_wrapper

    def uninstall(self) -> None:
        """Unregister the Blender timer callback if it is still registered."""
        self._require_owner_thread()
        tick_fn = self._registered_fn
        # Fence retained callbacks before consulting Blender: even failed native
        # teardown must never allow an old timer to drain a later generation.
        self._invalidate()
        if tick_fn is None:
            return

        import bpy

        if bpy.app.timers.is_registered(tick_fn):
            bpy.app.timers.unregister(tick_fn)

    def _invalidate(self) -> None:
        self._generation += 1
        self._registered_fn = None
        self._tick_fn = None

    def _require_owner_thread(self) -> None:
        if threading.get_ident() != self._owner_thread_ident:
            raise RuntimeError("Blender timers must be managed on their owner thread")

    def pumped_ms(self) -> float:
        """Return the most recent timer tick duration in milliseconds."""
        return self.stats.last_tick_ms

    def pump_count(self) -> int:
        """Return the number of timer ticks."""
        return self.stats.ticks

    def reset_stats(self) -> None:
        """Reset timer-pump counters."""
        self.stats.ticks = 0
        self.stats.overrun_cycles = 0
        self.stats.last_tick_ms = 0.0


class BlenderUiDispatcher(HostUiDispatcherBase):
    """Core-backed dispatcher for Blender interactive UI mode."""

    def __init__(
        self,
        *,
        timeout_ms: int = 30000,
        budget_ms: float = 200.0,
        active_interval_secs: float = 0.0,
        idle_interval_secs: float = 0.5,
        pump: Optional[BlenderTimerPump] = None,
    ) -> None:
        super().__init__()
        if timeout_ms <= 0:
            raise ValueError("timeout_ms must be > 0")
        if active_interval_secs < 0:
            raise ValueError("active_interval_secs must be >= 0")
        if idle_interval_secs <= 0:
            raise ValueError("idle_interval_secs must be > 0")
        self.timeout_ms = int(timeout_ms)
        self.budget_ms = float(budget_ms)
        self.active_interval_secs = float(active_interval_secs)
        self.idle_interval_secs = float(idle_interval_secs)
        self._pump = pump or BlenderTimerPump(budget_ms=budget_ms)
        self._host_dispatcher = QueueDispatcher()
        self._followups: Optional[AdaptivePumpPolicy] = None
        self._owner_thread_ident = threading.get_ident()

    @property
    def host_dispatcher(self) -> QueueDispatcher:
        """Expose the core dispatcher that backs HTTP main-thread routing."""
        return self._host_dispatcher

    @property
    def pump(self) -> BlenderTimerPump:
        """Return the Blender timer pump used by this dispatcher."""
        return self._pump

    def start(self) -> None:
        """Install the Blender timer pump."""
        self.start_pump()

    def stop(self) -> None:
        """Shutdown queued work and uninstall the Blender timer pump."""
        self.shutdown()
        self.stop_pump()

    def start_pump(self) -> None:
        """Ensure Blender timers are draining the core UI dispatcher queue."""
        if self.is_shutdown:
            raise RuntimeError("Blender UI dispatcher is shut down")
        self._pump.install(self._timer_tick)

    def stop_pump(self) -> None:
        """Detach the Blender timer pump."""
        self._require_owner_thread()
        self._followups = None
        self._pump.uninstall()

    def poke_host_pump(self) -> None:
        """Leave work for the persistent timer installed by the host owner.

        Core calls this hook synchronously from submitting worker threads.
        Blender's timer API is owner-thread-only, so submission cannot install
        or otherwise touch the native pump.
        """

    def active_count(self) -> int:
        """Return the number of currently executing main-thread jobs."""
        with self._lock:
            return len(self._active)

    def shutdown(self, reason: str = "Interrupted") -> int:
        """Shutdown queued work and the underlying core dispatcher."""
        self._host_dispatcher.shutdown()
        return super().shutdown(reason)

    def dispatch_callable(
        self,
        func: Callable[..., Any],
        *args: Any,
        affinity: str = "main",
        context: Any = None,
        action_name: str = "",
        skill_name: Optional[str] = None,
        execution: str = "sync",
        timeout_hint_secs: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        """Run ``func`` through the shared core UI dispatcher queue."""
        _ = (context, execution)
        if self.is_shutdown:
            raise RuntimeError("Blender UI dispatcher is shut down")
        affinity_norm = (affinity or "main").lower()
        if affinity_norm == "main" and threading.get_ident() == self._owner_thread_ident:
            return func(*args, **kwargs)

        request_id = self._request_id_for(func, action_name, skill_name)
        timeout_ms = self._timeout_ms_from_hint(timeout_hint_secs)
        admission_lock = threading.Lock()
        invocation_started = False
        invocation_expired = False

        def _invoke() -> Any:
            nonlocal invocation_started
            with admission_lock:
                if invocation_expired:
                    raise RuntimeError("Blender UI dispatch expired before execution")
                invocation_started = True
            return func(*args, **kwargs)

        outcome = self.submit_callable(request_id, _invoke, affinity=affinity_norm, timeout_ms=timeout_ms)
        if outcome.get("success"):
            return outcome.get("output")
        # Core may already have dequeued a timed-out job without admitting our
        # callable yet. Close admission atomically with its first invocation;
        # Core cancellation alone does not prevent that late job.execute().
        with admission_lock:
            cancel_pending = not invocation_started
            invocation_expired = cancel_pending
        if cancel_pending and affinity_norm == "main" and not self.is_shutdown:
            self.cancel(request_id)
        raise RuntimeError(outcome.get("error") or "Blender UI dispatch failed")

    def _timer_tick(self) -> Optional[float]:
        self._require_owner_thread()
        if self.is_shutdown:
            return None
        host = self._host_dispatcher.tick(16)
        _executed, remaining = self.drain_queue(self.budget_ms)
        if host.jobs_executed:
            # A serial client can capture the viewport before it submits the
            # next readback. Keep the timer responsive for one second without
            # using the zero-delay backlog interval on an empty queue.
            if self._followups is None:
                self._followups = AdaptivePumpPolicy(
                    active_interval_secs=min(self.idle_interval_secs, max(self.active_interval_secs, 1 / 60)),
                    idle_interval_secs=self.idle_interval_secs,
                    idle_delay_secs=1.0,
                    max_client_idle_secs=None,
                    clock=time.monotonic,
                )
            self._followups.mark_work_done(host.jobs_executed)
        if remaining or host.more_pending:
            return self.active_interval_secs
        return self._followups.next_interval() if self._followups else self.idle_interval_secs

    def drain_queue(self, budget_ms: float) -> tuple[int, int]:
        """Drain Core jobs only on the Blender owner thread."""
        self._require_owner_thread()
        return super().drain_queue(budget_ms)

    def _require_owner_thread(self) -> None:
        if threading.get_ident() != self._owner_thread_ident:
            raise RuntimeError("Blender UI work must drain on its owner thread")

    def _timeout_ms_from_hint(self, timeout_hint_secs: Optional[int]) -> Optional[int]:
        if timeout_hint_secs is None or timeout_hint_secs <= 0:
            return self.timeout_ms
        return int(timeout_hint_secs) * 1000

    @staticmethod
    def _request_id_for(func: Callable[..., Any], action_name: str, skill_name: Optional[str]) -> str:
        label_parts = [part for part in (skill_name, action_name, getattr(func, "__name__", "")) if part]
        label = ".".join(label_parts) or "blender-call"
        return f"{label}:{uuid.uuid4().hex}"


class BlenderCallableDispatcher:
    """Callable dispatcher driven by Blender's host tick loop."""

    def __init__(self, dispatcher: Optional[BlockingDispatcher] = None) -> None:
        self._dispatcher = dispatcher or BlockingDispatcher()

    @property
    def host_dispatcher(self) -> BlockingDispatcher:
        """Return the core dispatcher that backs HTTP main-thread routing."""
        return self._dispatcher

    def dispatch_callable(
        self,
        func: Callable[..., Any],
        *args: Any,
        affinity: str = "main",
        context: Any = None,
        action_name: str = "",
        skill_name: Optional[str] = None,
        execution: str = "sync",
        timeout_hint_secs: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        """Post ``func`` to Blender's main-thread queue and wait for its result."""
        _ = (affinity, context, action_name, skill_name, execution)

        def _invoke() -> Any:
            return func(*args, **kwargs)

        handle = self._dispatcher.post(_invoke)
        return handle.wait(timeout_hint_secs)

    def tick(self, max_jobs: int):
        """Drain queued callables from Blender's main thread."""
        return self._dispatcher.tick(max_jobs)

    def tick_blocking(self, max_jobs: int, timeout_ms: int):
        """Drain queued callables, blocking briefly while headless."""
        return self._dispatcher.tick_blocking(max_jobs, timeout_ms)

    def shutdown(self) -> None:
        """Stop accepting queued work."""
        self._dispatcher.shutdown()

    def is_shutdown(self) -> bool:
        """Return whether the underlying dispatcher is shut down."""
        return bool(self._dispatcher.is_shutdown())


class BlenderInlineCallableDispatcher:
    """Callable bridge used after the core dispatcher owns the main-thread hop."""

    def __init__(self, host_dispatcher: Any) -> None:
        self._host_dispatcher = host_dispatcher

    def dispatch_callable(
        self,
        func: Callable[..., Any],
        *args: Any,
        affinity: str = "main",
        context: Any = None,
        action_name: str = "",
        skill_name: Optional[str] = None,
        execution: str = "sync",
        timeout_hint_secs: Optional[int] = None,
        **kwargs: Any,
    ) -> Any:
        """Execute ``func`` inline once HTTP has dispatched onto Blender's thread."""
        _ = (affinity, context, action_name, skill_name, execution, timeout_hint_secs)
        return func(*args, **kwargs)

    def shutdown(self, reason: str = "Interrupted") -> Any:
        """Forward shutdown to the underlying host dispatcher when supported."""
        shutdown = getattr(self._host_dispatcher, "shutdown", None)
        if not callable(shutdown):
            return None
        try:
            return shutdown(reason)
        except TypeError:
            return shutdown()


class BlenderHost(HostAdapter):
    """Drive a dcc-mcp-core dispatcher from Blender's main thread.

    Blender exposes ``bpy.app.timers`` as its native idle primitive. In
    interactive mode this adapter registers the core dispatcher tick with that
    timer API; in background mode it uses :class:`HostAdapter`'s blocking loop.
    """

    def __init__(self, dispatcher, **kwargs) -> None:
        super().__init__(dispatcher, name=kwargs.pop("name", "blender-host"), **kwargs)
        self._timer_pump = BlenderTimerPump()

    @property
    def tick_thread_ident(self) -> Optional[int]:
        """Thread id of the most recent Blender timer tick."""
        return self._timer_pump.tick_thread_ident

    def is_background(self) -> bool:
        """Return whether Blender is running in background mode."""
        import bpy

        return bool(bpy.app.background)

    def attach_tick(self, tick_fn: TickFn) -> None:
        """Register ``tick_fn`` with ``bpy.app.timers``."""
        self._timer_pump.install(tick_fn)

    def detach_tick(self) -> None:
        """Unregister the Blender timer tick, if it is still registered."""
        self._timer_pump.uninstall()
