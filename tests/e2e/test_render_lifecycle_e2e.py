"""Real Blender E2E tests for scoped render lifecycle callbacks and receipts."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import dcc_mcp_core
import pytest

from dcc_mcp_blender import _render_job_ops as job_ops
from dcc_mcp_blender import _render_lifecycle as rl
from dcc_mcp_blender import _render_worker_receipt as receipt_mod
from dcc_mcp_blender import _resources
from tests.e2e.conftest import load_skill

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _setup_minimal_render_scene(tmp_path, name: str, output_png):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    # Use CPU Cycles (no OpenGL/WGL required) matching sibling headless E2E tests.
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 32
    scene.render.resolution_y = 32
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output_png)

    cam_data = bpy.data.cameras.new(f"Cam_{name}")
    cam = bpy.data.objects.new(f"Cam_{name}", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (0.0, -4.0, 0.0)
    cam.rotation_euler = (1.5708, 0.0, 0.0)
    scene.camera = cam

    mesh = bpy.data.meshes.new(f"Cube_{name}")
    obj = bpy.data.objects.new(f"Cube_{name}", mesh)
    scene.collection.objects.link(obj)

    blend_path = tmp_path / f"{name}.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    return blend_path


def _owned_render_counts(handles):
    import bpy

    ids = {id(h) for h in handles}
    return {
        name: sum(1 for h in getattr(bpy.app.handlers, name) if id(h) in ids) for name in rl.DEFAULT_RENDER_HANDLERS
    }


@pytest.mark.e2e
def test_real_blender_render_scoped_lifecycle_and_reopen(tmp_path):
    """Real CPU Cycles render via production render_scene emits scoped events and recovers receipts."""
    import bpy

    out_png = tmp_path / "frame_0001.png"
    scene_a = _setup_minimal_render_scene(tmp_path, "scene_a", out_png)
    scene_b = _setup_minimal_render_scene(tmp_path, "scene_b", tmp_path / "frame_b.png")
    bpy.ops.wm.open_mainfile(filepath=str(scene_a))

    # Add an unrelated render_complete handler that must survive binder.stop().
    unrelated = bpy.app.handlers.persistent(lambda *_args: None)
    bpy.app.handlers.render_complete.append(unrelated)
    baseline_totals = {name: len(getattr(bpy.app.handlers, name)) for name in rl.DEFAULT_RENDER_HANDLERS}

    instance_id = "blender-e2e-1"
    op_id = "render-op-e2e-1"

    bus = dcc_mcp_core.EventBus()
    bus_events = []
    bus.subscribe("task.completed", lambda **kw: bus_events.append(kw))

    class _NoopResourceHandle:
        def set_scene(self, _payload):
            pass

        def register_producer(self, _scheme, _producer):
            pass

    res_binder = _resources.BlenderResourceBinder(throttle_secs=0.05)
    assert res_binder.bind(SimpleNamespace(_server=SimpleNamespace(resources=lambda: _NoopResourceHandle()))) is True
    res_handles = res_binder.install_scene_events()

    binder = rl.RenderLifecycleBinder(
        rl.LifecycleCapability.authoritative(instance_id),
        event_bus=bus,
        resource_binder=res_binder,
    )

    render_tool = load_skill("blender-render", "render_scene")
    receipt_dir = tmp_path / "render_receipt"

    # Compute the deterministic request digest expected from render_scene.
    import json

    receipt_dir.mkdir()
    req_file = receipt_dir / "request.json"
    req_file.write_text(
        json.dumps({"job_id": op_id, "output_path": str(out_png), "write_still": True}),
        encoding="utf-8",
    )
    expected_sha = receipt_mod.file_hash(req_file)
    op = rl.OperationIdentity(instance_id, op_id, expected_sha, scene_epoch=res_binder.scene_epoch)

    # Unauthorized / cross-instance rejected.
    with pytest.raises(PermissionError):
        binder.authorize_subscription("other-instance", op, authorized=True)
    with pytest.raises(PermissionError):
        binder.authorize_subscription(instance_id, op, authorized=False)

    fast_sub = binder.authorize_subscription(instance_id, op, authorized=True, buffer_size=16)
    slow_sub = binder.authorize_subscription(instance_id, op, authorized=True, buffer_size=1)
    slow_sub.pause()

    handles = []
    try:
        # Production render_scene binds native callbacks, renders via CPU Cycles,
        # verifies the output file, and writes request.json + worker-status.json.
        idle_events = binder.metrics()["events_published"]
        idle_start = time.monotonic()
        cpu_start = time.process_time()
        time.sleep(0.1)
        idle_cpu = time.process_time() - cpu_start
        idle_elapsed = time.monotonic() - idle_start
        assert binder.metrics()["events_published"] == idle_events
        render_start = time.monotonic()
        result = render_tool.main(
            output_path=str(out_png),
            write_still=True,
            operation_id=op_id,
            receipt_dir=str(receipt_dir),
            lifecycle_binder=binder,
        )
        render_elapsed = time.monotonic() - render_start
        assert result["success"] is True, result
        assert result["context"]["request_sha256"] == expected_sha
        assert result["context"]["output_verified"] is True

        handles = binder.installed_callback_handles()
        assert len(handles) == 5
        assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 1)

        # Independent output readback.
        assert out_png.exists()
        raw_png = out_png.read_bytes()
        assert len(raw_png) > 64
        assert raw_png.startswith(_PNG_MAGIC)
        image = bpy.data.images.load(str(out_png), check_existing=False)
        try:
            assert tuple(image.size) == (32, 32)
            assert len(image.pixels) == 32 * 32 * 4
        finally:
            bpy.data.images.remove(image)

        # Emit one post-complete event while slow_sub is paused so buffer_size=1 genuinely evicts task.completed.
        binder.publish_lifecycle(op, "task.progress", {"detail": "post_complete_eviction"})

        # Fast subscriber observed the real native callback sequence, and Core EventBus saw task.completed.
        observed = []
        while True:
            ev = fast_sub.try_recv()
            if ev is None:
                break
            observed.append((ev["event_type"], ev["detail"]))
        assert ("task.started", "render_init") in observed
        assert ("task.completed", "render_complete") in observed
        assert observed[-1] == ("task.progress", "post_complete_eviction")
        assert len(bus_events) == 1
        assert bus_events[0]["operation_id"] == op_id

        # Slow buffer-1 consumer genuinely lost task.completed while paused; recover directly on slow_sub.
        assert slow_sub.dropped_count >= 1
        slow_sub.resume()
        evicted_view = slow_sub.try_recv()
        assert evicted_view is not None
        assert evicted_view["event_type"] == "task.progress"
        assert evicted_view["detail"] == "post_complete_eviction"
        assert slow_sub.try_recv() is None

        def _read_real_receipt(identity):
            return rl.AuthoritativeReceipt.from_worker_directory(
                identity.instance_id,
                identity.scene_epoch,
                receipt_dir,
                identity.operation_id,
                "render_probe",
                process_observed=False,
                output_verified=True,
            )

        assert slow_sub.reconcile_with(lambda _identity: None) == {
            "outcome": "indeterminate",
            "reason": "missing_authoritative_receipt",
        }
        recovery_start = time.monotonic()
        reconciled_slow = slow_sub.reconcile_with(_read_real_receipt)
        recovery_elapsed = time.monotonic() - recovery_start
        assert reconciled_slow["outcome"] == "terminal"
        assert reconciled_slow["state"] == "completed"
        assert reconciled_slow["receipt"].output_verified is True
        # Replay on the same subscriber is idempotent.
        assert slow_sub.reconcile_with(_read_real_receipt) == {"outcome": "duplicate_ignored"}

        # A second authorized subscriber independently recovers the same terminal receipt.
        reconciled_fast = fast_sub.reconcile_with(_read_real_receipt)
        assert reconciled_fast["outcome"] == "terminal"
        assert reconciled_fast["state"] == "completed"

        slow_sub.revoke()
        assert not slow_sub.is_active
        assert fast_sub.is_active
        assert slow_sub.reconcile_with(lambda _: pytest.fail("revoked reader invoked")) == {
            "outcome": "indeterminate",
            "reason": "subscription_revoked",
        }
        assert binder.metrics()["active_subscriptions"] == 1
        assert len(bus_events) == 1
        print(
            f"RENDER_LIFECYCLE idle_ms={idle_elapsed * 1000:.3f} idle_cpu_ms={idle_cpu * 1000:.3f} "
            f"render_ms={render_elapsed * 1000:.3f} recovery_ms={recovery_elapsed * 1000:.3f} "
            f"png_bytes={len(raw_png)} dropped={slow_sub.dropped_count}"
        )

        # Reopen A directly. A -> B -> A alone would pass a path-only change detector.
        initial_epoch = res_binder.scene_epoch
        bpy.ops.wm.open_mainfile(filepath=str(scene_a))
        assert res_binder.scene_epoch > initial_epoch
        assert binder.publish_lifecycle(op, "task.progress", {"detail": "same_path"}) is None
        assert binder.reconcile(op, reconciled_slow["receipt"])["reason"] == "stale_scene_epoch"
        assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 1)

        # A different path must also advance the scene epoch.
        epoch_before = res_binder.scene_epoch
        bpy.ops.wm.open_mainfile(filepath=str(scene_b))
        assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 1)
        assert res_binder.scene_epoch > epoch_before
        epoch_after_b = res_binder.scene_epoch
        bpy.ops.wm.open_mainfile(filepath=str(scene_a))
        assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 1)
        assert res_binder.scene_epoch > epoch_after_b

        # Both stale event publication and stale receipt reconciliation are rejected automatically.
        assert binder.publish_lifecycle(op, "task.progress", {"detail": "stale_after_reopen"}) is None
        assert binder.metrics()["stale_events_rejected"] >= 1
        stale_receipt = rl.AuthoritativeReceipt.from_worker_directory(
            instance_id,
            op.scene_epoch,
            receipt_dir,
            op_id,
            "render_probe",
            process_observed=False,
            output_verified=True,
        )
        assert binder.reconcile(op, stale_receipt) == {
            "outcome": "indeterminate",
            "reason": "stale_scene_epoch",
        }

        # Real Blender render failure via production render_scene (no camera) produces a real failed receipt.
        fail_dir = tmp_path / "fail_job"
        bpy.context.scene.camera = None
        fail_result = render_tool.main(
            output_path=str(tmp_path / "fail.png"),
            write_still=False,
            operation_id="render-op-fail",
            receipt_dir=str(fail_dir),
            lifecycle_binder=binder,
        )
        assert fail_result["success"] is False
        fail_sha = receipt_mod.file_hash(fail_dir / "request.json")
        fail_op = rl.OperationIdentity(instance_id, "render-op-fail", fail_sha, scene_epoch=res_binder.scene_epoch)
        fail_receipt = rl.AuthoritativeReceipt.from_worker_directory(
            instance_id,
            res_binder.scene_epoch,
            fail_dir,
            "render-op-fail",
            "render_probe",
            process_observed=False,
        )
        assert fail_receipt is not None and "no camera" in (fail_receipt.error or "").lower()
        assert binder.reconcile(fail_op, fail_receipt)["state"] == "failed"

        # Real owned worker cancellation writes a real worker-status.json receipt with status="cancelled".
        worker_script = tmp_path / "sleep_worker.py"
        worker_script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
        worker_out = tmp_path / "cancel_worker"
        worker_out.mkdir()
        job_ops.resume_owned_workers()
        submitted = job_ops.submit_owned_worker(
            Path(bpy.app.binary_path or sys.executable),
            worker_script,
            worker_out,
            "render_probe",
            {"scene": str(scene_a)},
            timeout_seconds=30,
        )
        assert submitted.get("success") is True, submitted
        cancel_ctx = submitted["context"]
        cancel_job_id = cancel_ctx["job_id"]
        cancel_dir = Path(cancel_ctx["job_directory"])
        cancel_sha = receipt_mod.file_hash(cancel_dir / "request.json")
        cancelled = job_ops.cancel_owned_worker(cancel_job_id, "render_probe", str(cancel_dir))
        assert cancelled.get("success") is True, cancelled

        cancel_op = rl.OperationIdentity(instance_id, cancel_job_id, cancel_sha, scene_epoch=res_binder.scene_epoch)
        cancel_receipt = rl.AuthoritativeReceipt.from_worker_directory(
            instance_id,
            res_binder.scene_epoch,
            cancel_dir,
            cancel_job_id,
            "render_probe",
            process_observed=False,
        )
        assert cancel_receipt is not None and cancel_receipt.status == "cancelled"
        assert binder.reconcile(cancel_op, cancel_receipt)["state"] == "cancelled"
    finally:
        binder.stop()
        res_binder.unbind()

    # Only adapter-owned handlers removed; unrelated handler remains untouched.
    assert binder.metrics()["active_subscriptions"] == 0
    assert not fast_sub.is_active
    assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 0)
    assert {name: len(getattr(bpy.app.handlers, name)) for name in rl.DEFAULT_RENDER_HANDLERS} == baseline_totals
    assert unrelated in bpy.app.handlers.render_complete
    bpy.app.handlers.render_complete.remove(unrelated)
    assert all(h not in bpy.app.handlers.load_post for h in res_handles)
