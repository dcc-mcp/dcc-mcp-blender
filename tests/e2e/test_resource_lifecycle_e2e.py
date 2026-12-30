"""Real Blender E2E regression tests for persistent scene lifecycle callbacks.

Verifies that ``BlenderResourceBinder`` preserves ``save_post``, ``load_post``,
and ``depsgraph_update_post`` handlers across ``open_mainfile`` file switches
and same-path reverts, keeps handler counts stable, respects the default
throttle window, and cleanly removes all adapter-owned handlers on ``unbind``.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Dict, List

import pytest

from dcc_mcp_blender._resources import (
    DEFAULT_SCENE_HANDLERS,
    DEFAULT_SCENE_THROTTLE_SECS,
    BlenderResourceBinder,
)


class _RecordingResourceHandle:
    """Thread-safe minimal stub mirroring Core's ``ResourceHandle``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.scene_payloads: List[Dict[str, Any]] = []
        self.producers: Dict[str, Any] = {}

    def set_scene(self, payload: Dict[str, Any]) -> None:
        with self._lock:
            self.scene_payloads.append(payload)

    def register_producer(self, scheme: str, producer: Any) -> None:
        with self._lock:
            self.producers[scheme] = producer

    def latest_scene(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self.scene_payloads[-1]) if self.scene_payloads else {}


class _FakeInnerServer:
    def __init__(self, handle: _RecordingResourceHandle) -> None:
        self._handle = handle

    def resources(self) -> _RecordingResourceHandle:
        return self._handle


class _FakeServer:
    def __init__(self, handle: _RecordingResourceHandle) -> None:
        self._server = _FakeInnerServer(handle)


def _snapshot_from_bpy() -> Dict[str, Any]:
    import bpy

    return {
        "filepath": os.path.normcase(os.path.abspath(bpy.data.filepath)) if bpy.data.filepath else "",
        "objects": sorted(obj.name for obj in bpy.data.objects),
    }


def _owned_handler_counts(handles: List[Any]) -> Dict[str, int]:
    import bpy

    handle_ids = {id(h) for h in handles}
    return {
        name: sum(1 for h in getattr(bpy.app.handlers, name) if id(h) in handle_ids) for name in DEFAULT_SCENE_HANDLERS
    }


def _wait_for_payload(handle: _RecordingResourceHandle, expected: Dict[str, Any], timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if handle.latest_scene() == expected:
            return
        time.sleep(0.05)
    assert handle.latest_scene() == expected


@pytest.mark.e2e
def test_scene_lifecycle_callbacks_persist_across_reopen_and_same_path_revert(tmp_path):
    """Handlers survive two-file switch, save, reopen, and same-path revert."""
    import bpy

    scene_a = tmp_path / "scene_a.blend"
    scene_b = tmp_path / "scene_b.blend"

    # Build two disposable saved scenes with distinct objects.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.data.objects.new("MarkerA", None)
    bpy.context.scene.collection.objects.link(bpy.data.objects["MarkerA"])
    bpy.ops.wm.save_as_mainfile(filepath=str(scene_a))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.data.objects.new("MarkerB", None)
    bpy.context.scene.collection.objects.link(bpy.data.objects["MarkerB"])
    bpy.ops.wm.save_as_mainfile(filepath=str(scene_b))

    expected_a = {"filepath": os.path.normcase(os.path.abspath(str(scene_a))), "objects": ["MarkerA"]}
    expected_b = {"filepath": os.path.normcase(os.path.abspath(str(scene_b))), "objects": ["MarkerB"]}

    # Open A and bind once with the real default throttle.
    bpy.ops.wm.open_mainfile(filepath=str(scene_a))
    baseline_totals = {name: len(getattr(bpy.app.handlers, name)) for name in DEFAULT_SCENE_HANDLERS}

    handle = _RecordingResourceHandle()
    server = _FakeServer(handle)
    binder = BlenderResourceBinder(
        snapshot_provider=_snapshot_from_bpy,
        throttle_secs=DEFAULT_SCENE_THROTTLE_SECS,
    )
    assert binder.bind(server) is True
    handles = binder.install_scene_events()
    assert len(handles) == 3
    assert _owned_handler_counts(handles) == dict.fromkeys(DEFAULT_SCENE_HANDLERS, 1)
    assert handle.latest_scene() == expected_a

    try:
        # 1. Open B from A: handlers survive and resource updates to B.
        bpy.ops.wm.open_mainfile(filepath=str(scene_b))
        assert _owned_handler_counts(handles) == dict.fromkeys(DEFAULT_SCENE_HANDLERS, 1)
        assert _snapshot_from_bpy() == expected_b
        _wait_for_payload(handle, expected_b)

        # 2. Save B: handlers remain single-registered (no accumulation).
        bpy.ops.wm.save_mainfile()
        assert _owned_handler_counts(handles) == dict.fromkeys(DEFAULT_SCENE_HANDLERS, 1)

        # 3. Reopen A: handlers remain single-registered and resource matches A.
        bpy.ops.wm.open_mainfile(filepath=str(scene_a))
        assert _owned_handler_counts(handles) == dict.fromkeys(DEFAULT_SCENE_HANDLERS, 1)
        assert _snapshot_from_bpy() == expected_a
        _wait_for_payload(handle, expected_a)

        # Repeated install_scene_events() is idempotent and does not duplicate.
        assert binder.install_scene_events() == handles
        assert _owned_handler_counts(handles) == dict.fromkeys(DEFAULT_SCENE_HANDLERS, 1)

        # 4. Same-path revert: make an unsaved benign edit, observe live update,
        # then reopen the SAME file path and verify saved state is restored.
        temp_obj = bpy.data.objects.new("TempUnsavedObj", None)
        bpy.context.scene.collection.objects.link(temp_obj)
        bpy.context.view_layer.update()
        expected_a_dirty = {
            "filepath": os.path.normcase(os.path.abspath(str(scene_a))),
            "objects": ["MarkerA", "TempUnsavedObj"],
        }
        assert _snapshot_from_bpy() == expected_a_dirty
        _wait_for_payload(handle, expected_a_dirty)

        bpy.ops.wm.open_mainfile(filepath=str(scene_a))
        assert _owned_handler_counts(handles) == dict.fromkeys(DEFAULT_SCENE_HANDLERS, 1)
        assert _snapshot_from_bpy() == expected_a
        _wait_for_payload(handle, expected_a)
    finally:
        # 5. Unbind removes exactly the adapter-owned handlers; idempotent.
        binder.unbind()
        binder.unbind()

    assert _owned_handler_counts(handles) == dict.fromkeys(DEFAULT_SCENE_HANDLERS, 0)
    assert {name: len(getattr(bpy.app.handlers, name)) for name in DEFAULT_SCENE_HANDLERS} == baseline_totals

    # After unbind, subsequent file opens/saves must not publish again.
    publish_count_after_unbind = binder.scene_publish_count
    bpy.ops.wm.open_mainfile(filepath=str(scene_b))
    time.sleep(DEFAULT_SCENE_THROTTLE_SECS + 0.15)
    assert binder.scene_publish_count == publish_count_after_unbind
    assert handle.latest_scene() == expected_a
