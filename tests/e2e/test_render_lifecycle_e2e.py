"""Real Blender E2E tests for scoped render lifecycle callbacks and receipts."""

from __future__ import annotations

import json

import pytest

from dcc_mcp_blender import _render_lifecycle as rl
from dcc_mcp_blender import _render_worker_receipt as receipt_mod

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _setup_minimal_render_scene(tmp_path, name: str, output_png):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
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
    """Real render emits scoped events, reconciles buffer-1 loss, survives reopen, and cleans up."""
    import bpy

    out_png = tmp_path / "frame_0001.png"
    scene_a = _setup_minimal_render_scene(tmp_path, "scene_a", out_png)
    scene_b = _setup_minimal_render_scene(tmp_path, "scene_b", tmp_path / "frame_b.png")
    bpy.ops.wm.open_mainfile(filepath=str(scene_a))

    # Add an unrelated render_complete handler that must survive binder.stop().
    unrelated = bpy.app.handlers.persistent(lambda *_args: None)
    bpy.app.handlers.render_complete.append(unrelated)
    baseline_totals = {name: len(getattr(bpy.app.handlers, name)) for name in rl.DEFAULT_RENDER_HANDLERS}

    request_path = tmp_path / "request.json"
    request_path.write_text(json.dumps({"scene": str(scene_a), "output": str(out_png)}), encoding="utf-8")
    request_sha = receipt_mod.file_hash(request_path)

    instance_id = "blender-e2e-1"
    op_id = "render-op-e2e-1"
    op = rl.OperationIdentity(instance_id, op_id, request_sha, scene_epoch=1)
    binder = rl.RenderLifecycleBinder(rl.LifecycleCapability.authoritative(instance_id))

    # Unauthorized / cross-instance rejected.
    with pytest.raises(PermissionError):
        binder.authorize_subscription("other-instance", op, authorized=True)
    with pytest.raises(PermissionError):
        binder.authorize_subscription(instance_id, op, authorized=False)

    fast_sub = binder.authorize_subscription(instance_id, op, authorized=True, buffer_size=16)
    slow_sub = binder.authorize_subscription(instance_id, op, authorized=True, buffer_size=1)
    slow_sub.pause()

    handles = binder.bind_render_events(op)
    try:
        assert len(handles) == 5
        assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 1)

        # Single actual disposable Blender render.
        bpy.ops.render.render(write_still=True)

        # Independent output readback.
        assert out_png.exists()
        raw_png = out_png.read_bytes()
        assert len(raw_png) > 64
        assert raw_png.startswith(_PNG_MAGIC)

        # Record durable worker-status.json receipt for the real completed render.
        receipt_mod.write_worker_status(
            tmp_path,
            {
                "job_id": op_id,
                "kind": "render_probe",
                "status": "completed",
                "request_sha256": request_sha,
                "artifact_path": str(out_png),
            },
        )

        # Fast subscriber observed the real native callback sequence.
        observed = []
        while True:
            ev = fast_sub.try_recv()
            if ev is None:
                break
            observed.append((ev["event_type"], ev["detail"]))
        assert ("task.started", "render_init") in observed
        assert ("task.completed", "render_complete") in observed
        assert observed[-1] == ("task.completed", "render_complete")

        # Slow buffer-1 consumer was paused during the render; recover via receipt with no rerender.
        assert slow_sub.dropped_count >= 1
        slow_sub.resume()
        reconciled = slow_sub.reconcile_with(
            lambda identity: rl.AuthoritativeReceipt.from_worker_directory(
                identity.instance_id,
                identity.scene_epoch,
                tmp_path,
                identity.operation_id,
                "render_probe",
                process_observed=False,
                output_verified=True,
            )
        )
        assert reconciled["outcome"] == "terminal"
        assert reconciled["state"] == "completed"
        assert reconciled["receipt"].output_verified is True
        assert slow_sub.reconcile_with(
            lambda identity: rl.AuthoritativeReceipt.from_worker_directory(
                identity.instance_id,
                identity.scene_epoch,
                tmp_path,
                identity.operation_id,
                "render_probe",
                process_observed=False,
                output_verified=True,
            )
        ) == {"outcome": "duplicate_ignored"}

        # Scene switch (A -> B) and same-path reopen (A -> A): persistent callbacks remain 1 each.
        bpy.ops.wm.open_mainfile(filepath=str(scene_b))
        assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 1)
        bpy.ops.wm.open_mainfile(filepath=str(scene_a))
        assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 1)

        # Advance epoch on same-path reopen; stale epoch-1 receipt/event rejected.
        binder.advance_scene_epoch(instance_id, op_id, 2)
        stale_receipt = rl.AuthoritativeReceipt.from_worker_directory(
            instance_id,
            1,
            tmp_path,
            op_id,
            "render_probe",
            process_observed=False,
            output_verified=True,
        )
        assert binder.reconcile(op, stale_receipt) == {
            "outcome": "indeterminate",
            "reason": "stale_scene_epoch",
        }

        # Explicit failed / cancelled receipts remain distinct.
        fail_op = rl.OperationIdentity(instance_id, "render-op-fail", request_sha, scene_epoch=2)
        assert (
            binder.reconcile(
                fail_op,
                rl.AuthoritativeReceipt(
                    identity=fail_op, status="failed", process_observed=False, error="render failed"
                ),
            )["state"]
            == "failed"
        )
        cancel_op = rl.OperationIdentity(instance_id, "render-op-cancel", request_sha, scene_epoch=2)
        assert (
            binder.reconcile(
                cancel_op,
                rl.AuthoritativeReceipt(identity=cancel_op, status="cancelled", process_observed=False),
            )["state"]
            == "cancelled"
        )
    finally:
        binder.stop()

    # Only adapter-owned handlers removed; unrelated handler remains untouched.
    assert _owned_render_counts(handles) == dict.fromkeys(rl.DEFAULT_RENDER_HANDLERS, 0)
    assert {name: len(getattr(bpy.app.handlers, name)) for name in rl.DEFAULT_RENDER_HANDLERS} == baseline_totals
    assert unrelated in bpy.app.handlers.render_complete
    bpy.app.handlers.render_complete.remove(unrelated)
