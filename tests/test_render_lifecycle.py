"""Unit tests for scoped render lifecycle callbacks and receipt reconciliation."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from dcc_mcp_blender import _render_lifecycle as rl
from dcc_mcp_blender import _render_worker_receipt as receipt_mod
from dcc_mcp_blender import _resources

SHA_A = "9ad7de7c72479a0e4351884f7e72e2aaae1ab7afe868423ce1a9ebab98f22d01"
SHA_B = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


def _authoritative_binder(instance_id: str = "blender-inst-1") -> rl.RenderLifecycleBinder:
    return rl.RenderLifecycleBinder(rl.LifecycleCapability.authoritative(instance_id))


def test_operation_identity_validation_and_resource_key():
    op = rl.OperationIdentity("inst-1", "job-42", SHA_A.upper(), scene_epoch=2)
    assert op.is_valid() is True
    assert op.request_sha256 == SHA_A
    assert op.resource_key() == "inst-1/job-42"
    assert op.with_scene_epoch(3).scene_epoch == 3

    assert rl.OperationIdentity("", "job-42", SHA_A).is_valid() is False
    assert rl.OperationIdentity("inst-1", " ", SHA_A).is_valid() is False
    assert rl.OperationIdentity("inst-1", "job-42", "short").is_valid() is False
    assert rl.OperationIdentity("inst-1", "job-42", "z" * 64).is_valid() is False
    assert rl.OperationIdentity("inst-1", "job-42", SHA_A, scene_epoch=-1).is_valid() is False


def test_dual_authorized_subscribers_and_rejection():
    binder = _authoritative_binder("blender-inst-1")
    op = rl.OperationIdentity("blender-inst-1", "job-42", SHA_A, scene_epoch=1)
    other_op = rl.OperationIdentity("blender-inst-1", "job-99", SHA_B, scene_epoch=1)

    with pytest.raises(PermissionError):
        binder.authorize_subscription("blender-inst-1", op, authorized=False)
    with pytest.raises(PermissionError):
        binder.authorize_subscription("blender-inst-other", op, authorized=True)
    with pytest.raises(ValueError):
        binder.authorize_subscription(
            "blender-inst-1",
            rl.OperationIdentity("blender-inst-1", "j", "short"),
            authorized=True,
        )

    sub1 = binder.authorize_subscription("blender-inst-1", op, authorized=True)
    sub2 = binder.authorize_subscription("blender-inst-1", op, authorized=True)
    unrelated = binder.authorize_subscription("blender-inst-1", other_op, authorized=True)
    assert binder.active_subscription_count() == 3

    binder.publish_lifecycle(op, "task.completed", {"detail": "render_complete"})

    e1 = sub1.try_recv()
    e2 = sub2.try_recv()
    assert e1 is not None and e2 is not None
    assert e1["event_type"] == "task.completed"
    assert e1["operation_id"] == e2["operation_id"] == "job-42"
    assert e1["request_sha256"] == SHA_A
    assert e1["scene_epoch"] == 1
    assert unrelated.try_recv() is None


def test_slow_buffer_1_consumer_recovers_from_worker_status_receipt(tmp_path):
    binder = _authoritative_binder("blender-inst-1")
    op = rl.OperationIdentity("blender-inst-1", "job-buf1", SHA_A, scene_epoch=1)

    fast = binder.authorize_subscription("blender-inst-1", op, authorized=True, buffer_size=8)
    slow = binder.authorize_subscription("blender-inst-1", op, authorized=True, buffer_size=1)
    slow.pause()

    binder.publish_lifecycle(op, "task.started", {"detail": "render_init"})
    binder.publish_lifecycle(op, "task.progress", {"detail": "render_pre"})
    binder.publish_lifecycle(op, "task.completed", {"detail": "render_complete"})

    # Fast subscriber sees the full ordered sequence.
    assert [fast.try_recv()["event_type"] for _ in range(3)] == [
        "task.started",
        "task.progress",
        "task.completed",
    ]

    # While paused with buffer_size=1, slow dropped earlier events.
    assert slow.try_recv() is None
    assert slow.dropped_count == 2
    slow.resume()
    remaining = slow.try_recv()
    assert remaining is not None
    assert slow.try_recv() is None

    # Write a real request.json + worker-status.json receipt and reconcile.
    req_path = tmp_path / "request.json"
    req_path.write_text(json.dumps({"job_id": op.operation_id}), encoding="utf-8")
    req_sha = receipt_mod.file_hash(req_path)
    op_real = op.with_scene_epoch(1)
    op_real.request_sha256 = req_sha
    receipt_mod.write_worker_status(
        tmp_path,
        {
            "job_id": op.operation_id,
            "kind": "render_probe",
            "status": "completed",
            "request_sha256": req_sha,
            "artifact_path": str(tmp_path / "frame.png"),
        },
    )

    sub_real = binder.authorize_subscription("blender-inst-1", op_real, authorized=True, buffer_size=1)
    outcome = sub_real.reconcile_with(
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
    assert outcome["outcome"] == "terminal"
    assert outcome["state"] == "completed"
    assert outcome["receipt"].output_verified is True

    # Replay is idempotent.
    replay = sub_real.reconcile_with(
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
    assert replay == {"outcome": "duplicate_ignored"}

    metrics = binder.metrics()
    assert metrics["events_published"] == 3
    assert metrics["events_dropped"] == 2
    assert metrics["reconciliations"] == 2
    assert metrics["duplicates_ignored"] == 1


def test_progress_only_invalid_missing_stale_and_terminal_failures():
    memory_binder = rl.RenderLifecycleBinder(rl.LifecycleCapability.progress_only_capability("blender-inst-1"))
    op = rl.OperationIdentity("blender-inst-1", "mem-job", SHA_A, scene_epoch=1)
    receipt = rl.AuthoritativeReceipt(
        identity=op,
        status="completed",
        process_observed=False,
        output_verified=False,
    )
    assert memory_binder.reconcile(op, receipt) == {
        "outcome": "indeterminate",
        "reason": "progress_only_source",
    }

    binder = _authoritative_binder("blender-inst-1")
    assert binder.reconcile(op, None) == {
        "outcome": "indeterminate",
        "reason": "missing_authoritative_receipt",
    }
    assert binder.reconcile(
        op,
        rl.AuthoritativeReceipt(identity=op, status="running", process_observed=False),
    ) == {"outcome": "indeterminate", "reason": "running_without_observed_process"}
    assert binder.reconcile(
        op,
        rl.AuthoritativeReceipt(identity=op, status="running", process_observed=True),
    ) == {"outcome": "in_progress", "state": "running"}

    tampered = rl.AuthoritativeReceipt(
        identity=rl.OperationIdentity("blender-inst-1", "mem-job", SHA_B, scene_epoch=1),
        status="completed",
        process_observed=False,
    )
    assert binder.reconcile(op, tampered) == {
        "outcome": "indeterminate",
        "reason": "request_sha256_mismatch",
    }

    # Same-path reopen advances scene_epoch and rejects older generation.
    binder.advance_scene_epoch("blender-inst-1", "mem-job", 2)
    assert binder.reconcile(op, receipt) == {
        "outcome": "indeterminate",
        "reason": "stale_scene_epoch",
    }

    # Explicit failed and cancelled states remain distinct.
    fail_op = rl.OperationIdentity("blender-inst-1", "job-fail", SHA_A, scene_epoch=2)
    fail_out = binder.reconcile(
        fail_op,
        rl.AuthoritativeReceipt(identity=fail_op, status="failed", process_observed=False, error="exit 1"),
    )
    assert fail_out["outcome"] == "terminal" and fail_out["state"] == "failed"

    cancel_op = rl.OperationIdentity("blender-inst-1", "job-cancel", SHA_B, scene_epoch=2)
    cancel_out = binder.reconcile(
        cancel_op,
        rl.AuthoritativeReceipt(identity=cancel_op, status="cancelled", process_observed=False),
    )
    assert cancel_out["outcome"] == "terminal" and cancel_out["state"] == "cancelled"


def test_persistent_render_handlers_and_owned_cleanup(monkeypatch):
    wrapped = []

    def _persistent(fn):
        def _proxy(*args, **kwargs):
            return fn(*args, **kwargs)

        wrapped.append((fn, _proxy))
        return _proxy

    unrelated = object()
    handlers_ns = SimpleNamespace(
        render_init=[],
        render_pre=[],
        render_write=[],
        render_complete=[unrelated],
        render_cancel=[],
        persistent=_persistent,
    )
    fake_bpy = SimpleNamespace(app=SimpleNamespace(handlers=handlers_ns))
    monkeypatch.setattr(_resources, "_bpy", lambda: fake_bpy)

    binder = _authoritative_binder("blender-inst-1")
    op = rl.OperationIdentity("blender-inst-1", "job-render", SHA_A, scene_epoch=1)
    sub = binder.authorize_subscription("blender-inst-1", op, authorized=True)

    handles = binder.bind_render_events(op)
    assert len(handles) == 5
    assert len(wrapped) == 5
    # Idempotent repeated bind does not duplicate handlers.
    assert binder.bind_render_events(op) == handles
    assert len(handlers_ns.render_complete) == 2

    # Trigger native render callbacks in order.
    handlers_ns.render_init[0](None)
    handlers_ns.render_pre[0](None)
    handlers_ns.render_write[0](None)
    handlers_ns.render_complete[1](None)

    events = [sub.try_recv() for _ in range(4)]
    assert [(e["event_type"], e["detail"]) for e in events] == [
        ("task.started", "render_init"),
        ("task.progress", "render_pre"),
        ("task.progress", "render_write"),
        ("task.completed", "render_complete"),
    ]

    # Stop removes ONLY adapter-owned handlers; unrelated handler stays.
    binder.stop()
    assert handlers_ns.render_init == []
    assert handlers_ns.render_pre == []
    assert handlers_ns.render_write == []
    assert handlers_ns.render_complete == [unrelated]
    assert handlers_ns.render_cancel == []
    assert binder.active_subscription_count() == 0
    assert sub.reconcile_with(lambda _: None) == {
        "outcome": "indeterminate",
        "reason": "subscription_revoked",
    }
