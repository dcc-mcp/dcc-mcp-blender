"""Real headless Blender E2E tests for blender-motion-tracking and blender-masking."""

from __future__ import annotations

import time

import pytest

bpy = pytest.importorskip("bpy")
pytestmark = pytest.mark.e2e

from dcc_mcp_blender import _mask_ops as mask_ops  # noqa: E402
from dcc_mcp_blender import _motion_tracking_jobs as mt_jobs  # noqa: E402
from dcc_mcp_blender import _motion_tracking_ops as mt_ops  # noqa: E402


def _make_moving_dot_sequence(seq_dir, count=6, size=64):
    seq_dir.mkdir(parents=True, exist_ok=True)
    img = bpy.data.images.new("mt_dot_gen", width=size, height=size, alpha=False)
    try:
        for frame in range(1, count + 1):
            px = [0.0] * (size * size * 4)
            cx = 16 + (frame - 1) * 4
            cy = size // 2
            for y in range(cy - 4, cy + 4):
                for x in range(cx - 4, cx + 4):
                    idx = (y * size + x) * 4
                    px[idx] = px[idx + 1] = px[idx + 2] = 1.0
                    px[idx + 3] = 1.0
            img.pixels.foreach_set(px)
            img.filepath_raw = str(seq_dir / ("frame_{:04d}.png".format(frame)))
            img.file_format = "PNG"
            img.save()
    finally:
        bpy.data.images.remove(img)
    return str(seq_dir / "frame_0001.png")


def _clear_clips_and_masks():
    for clip in list(bpy.data.movieclips):
        bpy.data.movieclips.remove(clip)
    for mask in list(bpy.data.masks):
        bpy.data.masks.remove(mask)


def test_motion_tracking_bounded_forward_backward_and_missing_frames(tmp_path):
    _clear_clips_and_masks()
    seq_dir = tmp_path / "seq_track"
    first_frame = _make_moving_dot_sequence(seq_dir, count=6)

    loaded = mt_ops.load_movie_clip(first_frame, clip_name="SyntheticSeq")
    assert loaded["success"], loaded
    assert loaded["context"]["clip"]["frame_duration"] == 6
    assert loaded["context"]["clip"]["missing_frame_count"] == 0

    added = mt_ops.add_tracking_track("SyntheticSeq", "Dot", 1, [16.0 / 64.0, 32.0 / 64.0])
    assert added["success"], added

    # Bounded forward track [1, 4] must not spill past frame 4.
    tracked = mt_ops.track_markers_bounded("SyntheticSeq", 1, 4, direction="forward", track_names=["Dot"])
    assert tracked["success"], tracked
    listed = mt_ops.list_tracking_tracks("SyntheticSeq", include_markers=True)
    frames = [m["frame"] for m in listed["context"]["tracks"][0]["markers"]]
    assert frames == [1, 2, 3, 4], frames

    # Bounded backward track [2, 4] stays inside [2, 4].
    tracked_back = mt_ops.track_markers_bounded("SyntheticSeq", 2, 4, direction="backward", track_names=["Dot"])
    assert tracked_back["success"], tracked_back

    # Mute bounded range and verify read-only counts.
    muted = mt_ops.mute_tracking_markers("SyntheticSeq", "Dot", mute=True, frame_start=3, frame_end=4)
    assert muted["success"] and muted["context"]["updated_count"] == 2, muted

    # Stabilization configuration and readback.
    stab = mt_ops.configure_stabilization(
        "SyntheticSeq",
        enabled=True,
        anchor_frame=1,
        filter_type="BICUBIC",
        location_tracks=["Dot"],
    )
    assert stab["success"] and stab["context"]["stabilization"]["location_tracks"] == ["Dot"], stab
    stab_status = mt_ops.get_stabilization_status("SyntheticSeq")
    assert stab_status["success"] and stab_status["context"]["stabilization"]["use_2d_stabilization"] is True

    # Delete a frame on disk and verify read-only diagnostic reports it without solving.
    (seq_dir / "frame_0003.png").unlink()
    diag = mt_ops.inspect_movie_clip("SyntheticSeq")
    assert diag["success"] and diag["context"]["clip"]["missing_frames"] == [3], diag


def test_tracking_job_lifecycle_and_cancellation(tmp_path):
    _clear_clips_and_masks()
    first_frame = _make_moving_dot_sequence(tmp_path / "seq_job", count=6)
    loaded = mt_ops.load_movie_clip(first_frame, clip_name="JobSeq")
    assert loaded["success"], loaded
    assert mt_ops.add_tracking_track("JobSeq", "Dot", 1, [16.0 / 64.0, 32.0 / 64.0])["success"]

    started = mt_jobs.start_tracking_job(
        "track",
        "JobSeq",
        frame_start=1,
        frame_end=5,
        direction="forward",
        track_names=["Dot"],
    )
    assert started["success"], started
    job_id = started["context"]["job"]["job_id"]
    deadline = time.monotonic() + 60.0
    job_state = None
    while time.monotonic() < deadline:
        status = mt_jobs.get_tracking_job(job_id)
        assert status["success"], status
        job_state = status["context"]["job"]
        if job_state["state"] not in ("running", "cancelling"):
            break
        time.sleep(0.25)
    assert job_state is not None and job_state["state"] == "succeeded", job_state
    assert job_state["progress"] == 1.0
    assert job_state["result"]["steps_completed"] == 4

    # Launch a second job and cancel it cleanly.
    started_cancel = mt_jobs.start_tracking_job(
        "track",
        "JobSeq",
        frame_start=1,
        frame_end=6,
        direction="forward",
        track_names=["Dot"],
    )
    assert started_cancel["success"], started_cancel
    cancel_id = started_cancel["context"]["job"]["job_id"]
    cancelled = mt_jobs.cancel_tracking_job(cancel_id)
    assert cancelled["success"], cancelled
    assert cancelled["context"]["job"]["state"] in ("cancelled", "succeeded"), cancelled


def test_masking_layers_splines_feather_parenting_and_animation(tmp_path):
    _clear_clips_and_masks()
    first_frame = _make_moving_dot_sequence(tmp_path / "seq_mask", count=4)
    assert mt_ops.load_movie_clip(first_frame, clip_name="MaskPlate")["success"]
    assert mt_ops.add_tracking_track("MaskPlate", "Anchor", 1, [0.25, 0.5])["success"]

    assert mask_ops.create_mask("RotoMask", frame_start=1, frame_end=4)["success"]
    assert mask_ops.create_mask_layer("RotoMask", "Subject", alpha=0.9, blend="ADD", falloff="SMOOTH")["success"]
    spline = mask_ops.create_mask_spline(
        "RotoMask",
        "Subject",
        points=[
            {"co": [0.2, 0.2], "handle_type": "AUTO", "weight": 0.6},
            {"co": [0.6, 0.2]},
            {"co": [0.4, 0.7]},
        ],
        use_cyclic=True,
    )
    assert spline["success"] and spline["context"]["spline"]["point_count"] == 3, spline

    feather = mask_ops.set_mask_feather("RotoMask", "Subject", 0, 0, weight=0.4)
    assert feather["success"] and feather["context"]["point"]["weight"] == 0.4, feather

    # Adding feather contour vertices requires an initialized IMAGE_EDITOR view2d;
    # in headless mode it must fail cleanly rather than silently returning success.
    feather_pt = mask_ops.set_mask_feather("RotoMask", "Subject", 0, 0, add_feather_point=[0.25, 0.25])
    if feather_pt["success"]:
        assert feather_pt["context"]["point"]["feather_count"] > 0, feather_pt
    else:
        assert feather_pt["context"]["code"] in ("FEATHER_VIEW_UNAVAILABLE", "MASK_OPERATOR_FAILED"), feather_pt

    parented = mask_ops.set_mask_parent("RotoMask", "Subject", 0, clip_name="MaskPlate", track_name="Anchor")
    assert parented["success"] and parented["context"]["updated_points"] == 3, parented

    bpy.context.scene.frame_set(2)
    k1 = mask_ops.keyframe_mask("RotoMask", frame=1, layer_name="Subject", alpha=0.9, shape_key=True)
    assert k1["success"] and k1["context"]["inserted_alpha"] and k1["context"]["inserted_shape_key"], k1
    assert int(bpy.context.scene.frame_current) == 2
    k2 = mask_ops.keyframe_mask("RotoMask", frame=4, layer_name="Subject", alpha=0.2, shape_key=True)
    assert k2["success"] and k2["context"]["animation"]["has_animation"], k2
    assert int(bpy.context.scene.frame_current) == 2

    info = mask_ops.inspect_mask("RotoMask")
    assert info["success"] and info["context"]["mask"]["layers"][0]["splines"][0]["parented_point_count"] == 3


def test_motion_tracking_backward_from_single_marker_detect_non_first_and_frame_start(tmp_path):
    _clear_clips_and_masks()
    first_frame = _make_moving_dot_sequence(tmp_path / "seq_p0", count=6)

    # 1. Backward tracking starting ONLY from a frame-5 marker must track 2..5
    # and never write an unmuted marker at frame 1.
    loaded = mt_ops.load_movie_clip(first_frame, clip_name="BackOnly")
    assert loaded["success"], loaded
    cx5 = (16 + 4 * 4) / 64.0
    assert mt_ops.add_tracking_track("BackOnly", "Dot5", 5, [cx5, 32.0 / 64.0])["success"]
    back = mt_ops.track_markers_bounded("BackOnly", 2, 5, direction="backward", track_names=["Dot5"])
    assert back["success"], back
    markers = mt_ops.list_tracking_tracks("BackOnly", include_markers=True)["context"]["tracks"][0]["markers"]
    assert [m["frame"] for m in markers] == [2, 3, 4, 5], markers
    assert all(not m["mute"] for m in markers), markers

    # 2. detect_tracking_features on a non-first frame must place markers at that frame.
    det = mt_ops.detect_tracking_features("BackOnly", frame=4, margin=4, threshold=0.1, min_distance=8)
    assert det["success"] and det["context"]["added_tracks"] > 0, det
    tracks = mt_ops.list_tracking_tracks("BackOnly", include_markers=True)["context"]["tracks"]
    new_frames = {m["frame"] for t in tracks if t["name"] != "Dot5" for m in t["markers"]}
    assert new_frames == {4}, new_frames

    # 3. frame_start=101 load + detect + bounded track must use clip-local frames without crashing.
    loaded_offset = mt_ops.load_movie_clip(first_frame, clip_name="Offset101", frame_start=101)
    assert loaded_offset["success"], loaded_offset
    assert loaded_offset["context"]["clip"]["frame_start"] == 101
    assert loaded_offset["context"]["clip"]["frame_end"] == 106

    det_off = mt_ops.detect_tracking_features("Offset101", frame=101, margin=4, threshold=0.1, min_distance=8)
    assert det_off["success"] and det_off["context"]["added_tracks"] > 0, det_off
    det_tracks = mt_ops.list_tracking_tracks("Offset101", include_markers=True)["context"]["tracks"]
    det_frames = {m["frame"] for t in det_tracks for m in t["markers"]}
    assert det_frames == {101}, det_frames

    assert mt_ops.add_tracking_track("Offset101", "Dot101", 101, [16.0 / 64.0, 32.0 / 64.0])["success"]
    tr_off = mt_ops.track_markers_bounded("Offset101", 101, 104, direction="forward", track_names=["Dot101"])
    assert tr_off["success"], tr_off
    dot101 = next(
        t
        for t in mt_ops.list_tracking_tracks("Offset101", include_markers=True)["context"]["tracks"]
        if t["name"] == "Dot101"
    )
    assert [m["frame"] for m in dot101["markers"]] == [101, 102, 103, 104], dot101["markers"]

    # Detached worker job with frame_start=101 must also succeed cleanly.
    job = mt_jobs.start_tracking_job(
        "track",
        "Offset101",
        frame_start=101,
        frame_end=105,
        direction="forward",
        track_names=["Dot101"],
    )
    assert job["success"], job
    job_id = job["context"]["job"]["job_id"]
    deadline = time.monotonic() + 60.0
    job_state = None
    while time.monotonic() < deadline:
        status = mt_jobs.get_tracking_job(job_id)
        assert status["success"], status
        job_state = status["context"]["job"]
        if job_state["state"] not in ("running", "cancelling"):
            break
        time.sleep(0.25)
    assert job_state is not None and job_state["state"] == "succeeded", job_state
