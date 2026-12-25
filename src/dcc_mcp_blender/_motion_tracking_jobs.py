"""Isolated background jobs for long-running motion tracking and camera solving.

Follows the repository's detached Blender worker pattern so long tracking or
solving passes expose live progress via ``status.json``, persist a structured
receipt in ``result.json``, and support reliable process-level cancellation
without freezing the interactive Blender session.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from dcc_mcp_core.skill import skill_exception, skill_success

from dcc_mcp_blender._motion_tracking_ops import (
    TRACK_DIRECTIONS,
    _clip_by_name,
    _clip_frame_bounds,
    _fail,
    _is_strict_int,
    _tracking_object,
    _validate_solve_preconditions,
    validate_frame_range,
)

JOB_TYPES = frozenset({"track", "solve"})
ACTIVE = frozenset({"running", "cancelling"})
JOBS: Dict[str, Dict[str, Any]] = {}
LOCK = threading.RLock()
MAX_JOBS = 16
MAX_STORED_LOGS = 8192


def _tail(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-MAX_STORED_LOGS:]
    except OSError:
        return ""


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _persist(job: Dict[str, Any]) -> Dict[str, Any]:
    visible = {key: value for key, value in job.items() if key not in ("process", "thread")}
    try:
        path = Path(job["job_directory"]) / "status.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(visible, indent=2), encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass
    return visible


def _worker_script() -> str:
    """Return the detached Blender worker source for tracking/solving jobs."""
    return r"""
import json
import sys
from pathlib import Path

import bpy


def write_status(path, payload):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def clip_editor_context(clip, frame=None):
    win = bpy.context.window
    screen = win.screen
    area = next((a for a in screen.areas if a.type == "CLIP_EDITOR"), screen.areas[0])
    old_type = area.type
    if old_type != "CLIP_EDITOR":
        area.type = "CLIP_EDITOR"
    space = area.spaces.active
    old_clip = getattr(space, "clip", None)
    old_mode = getattr(space, "mode", None)
    clip_user = getattr(space, "clip_user", None)
    old_clip_frame = int(clip_user.frame_current) if (clip_user is not None and hasattr(clip_user, "frame_current")) else None
    space.clip = clip
    if hasattr(space, "mode"):
        space.mode = "TRACKING"
    if clip_user is not None and hasattr(clip_user, "frame_current"):
        clip_user.frame_current = int(frame) if frame is not None else int(bpy.context.scene.frame_current)
    region = next((r for r in area.regions if r.type == "WINDOW"), area.regions[-1])
    return win, screen, area, region, space, old_type, old_clip, old_mode, old_clip_frame


def scene_to_clip_frame(clip, scene_frame):
    return int(scene_frame) - int(getattr(clip, "frame_start", 1)) + 1


def clip_frame_bounds(clip):
    start = int(getattr(clip, "frame_start", 1))
    duration = max(0, int(getattr(clip, "frame_duration", 0)))
    return (start, start) if duration <= 0 else (start, start + duration - 1)


def camera_summary(cam):
    pp = getattr(cam, "principal_point", (0.0, 0.0))
    return {
        "distortion_model": str(getattr(cam, "distortion_model", "")),
        "units": str(getattr(cam, "units", "")),
        "focal_length": round(float(getattr(cam, "focal_length", 0.0)), 6),
        "sensor_width": round(float(getattr(cam, "sensor_width", 0.0)), 6),
        "pixel_aspect": round(float(getattr(cam, "pixel_aspect", 1.0)), 6),
        "principal_point": [round(float(pp[0]), 6), round(float(pp[1]), 6)],
        "k1": round(float(getattr(cam, "k1", 0.0)), 6),
        "k2": round(float(getattr(cam, "k2", 0.0)), 6),
        "k3": round(float(getattr(cam, "k3", 0.0)), 6),
    }


def clip_counts(clip):
    track_count = 0
    marker_count = 0
    muted_count = 0
    bundle_count = 0
    for obj in clip.tracking.objects:
        for t in obj.tracks:
            track_count += 1
            if getattr(t, "has_bundle", False):
                bundle_count += 1
            for m in t.markers:
                marker_count += 1
                if getattr(m, "mute", False):
                    muted_count += 1
    return {
        "tracking_object_count": len(clip.tracking.objects),
        "track_count": track_count,
        "marker_count": marker_count,
        "muted_marker_count": muted_count,
        "bundle_count": bundle_count,
    }


request = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
job_dir = Path(request["job_directory"])
progress_path = job_dir / "progress.json"
result_path = job_dir / "result.json"

clip = bpy.data.movieclips.get(request["clip_name"])
if clip is None:
    raise RuntimeError("Unknown movie clip: " + str(request["clip_name"]))

obj_name = request.get("tracking_object")
obj = None
if obj_name:
    obj = next((o for o in clip.tracking.objects if o.name == obj_name), None)
else:
    obj = next((o for o in clip.tracking.objects if getattr(o, "is_camera", False)), None)
    if obj is None and len(clip.tracking.objects) > 0:
        obj = clip.tracking.objects[0]
if obj is None:
    raise RuntimeError("Unknown tracking object: " + str(obj_name))

for idx, candidate in enumerate(clip.tracking.objects):
    if candidate == obj:
        clip.tracking.active_object_index = idx
        break

job_type = request["job_type"]
win, screen, area, region, space, old_type, old_clip, old_mode, old_clip_frame = clip_editor_context(clip)
try:
    with bpy.context.temp_override(window=win, screen=screen, area=area, region=region, space_data=space):
        if job_type == "track":
            clip_start, clip_end = clip_frame_bounds(clip)
            lo = int(request["frame_start"])
            hi = int(request["frame_end"])
            if lo < clip_start or hi > clip_end or lo >= hi:
                raise RuntimeError(
                    "Invalid tracking frame range [{}, {}] for clip bounds [{}, {}]".format(
                        lo, hi, clip_start, clip_end
                    )
                )
            local_lo = scene_to_clip_frame(clip, lo)
            local_hi = scene_to_clip_frame(clip, hi)
            backwards = request["direction"] == "backward"
            raw_track_names = request.get("track_names")
            if raw_track_names is not None:
                if not isinstance(raw_track_names, list) or not raw_track_names:
                    raise RuntimeError("track_names must be a non-empty list")
                missing = [n for n in raw_track_names if n not in obj.tracks]
                if missing:
                    raise RuntimeError("Unknown track(s): " + ", ".join(sorted(missing)))
                requested = set(raw_track_names)
            else:
                requested = None
            selected = [t for t in obj.tracks if requested is None or t.name in requested]
            if not selected:
                raise RuntimeError("No tracks available to track on " + str(clip.name))
            total = len(selected)
            scene = bpy.context.scene
            saved_start = int(scene.frame_start)
            saved_end = int(scene.frame_end)
            saved_frame = int(scene.frame_current)
            clip_user = getattr(space, "clip_user", None)
            try:
                scene.frame_start = lo
                scene.frame_end = hi
                start_frame = hi if backwards else lo
                for track_idx, track in enumerate(selected, 1):
                    prior = {int(m.frame) for m in track.markers}
                    for other in obj.tracks:
                        other.select = other == track
                    scene.frame_set(start_frame)
                    if clip_user is not None and hasattr(clip_user, "frame_current"):
                        clip_user.frame_current = start_frame
                    op_result = bpy.ops.clip.track_markers(backwards=backwards, sequence=True)
                    if "FINISHED" not in op_result:
                        raise RuntimeError("bpy.ops.clip.track_markers did not finish: " + str(sorted(op_result)))
                    for marker in list(track.markers):
                        frame_num = int(marker.frame)
                        if (
                            (frame_num < local_lo or frame_num > local_hi)
                            and frame_num not in prior
                            and getattr(marker, "mute", False)
                        ):
                            track.markers.delete_frame(frame_num)
                    write_status(
                        progress_path,
                        {
                            "state": "running",
                            "current_frame": lo if backwards else hi,
                            "steps_completed": track_idx * (hi - lo),
                            "total_steps": total * (hi - lo),
                            "progress": round(float(track_idx) / float(total), 4),
                        },
                    )
            finally:
                scene.frame_start = saved_start
                scene.frame_end = saved_end
                scene.frame_set(saved_frame)
            payload = {
                "job_type": "track",
                "clip_name": clip.name,
                "tracking_object": obj.name,
                "frame_start": lo,
                "frame_end": hi,
                "direction": request["direction"],
                "steps_completed": hi - lo,
                "tracked_names": [t.name for t in selected],
                "counts": clip_counts(clip),
            }
        else:
            settings = getattr(clip.tracking, "settings", None)
            use_tripod = bool(getattr(settings, "use_tripod_solver", False))
            use_auto_kf = bool(getattr(settings, "use_keyframe_selection", False))
            if len(obj.tracks) < 8 and not use_tripod:
                raise RuntimeError(
                    "Solve requires at least 8 tracks (or tripod solver); found {}".format(len(obj.tracks))
                )
            if not use_tripod and not use_auto_kf:
                duration = max(0, int(getattr(clip, "frame_duration", 0)))
                ka = int(getattr(obj, "keyframe_a", 1))
                kb = int(getattr(obj, "keyframe_b", 1))
                if ka < 1 or kb < 1 or ka > duration or kb > duration or ka == kb:
                    raise RuntimeError(
                        "Solver keyframes ({}, {}) must be distinct within clip duration 1..{}".format(ka, kb, duration)
                    )
            write_status(
                progress_path,
                {
                    "state": "running",
                    "steps_completed": 0,
                    "total_steps": 1,
                    "progress": 0.1,
                },
            )
            if request.get("clear_existing"):
                bpy.ops.clip.clear_solution()
            op_result = bpy.ops.clip.solve_camera()
            if "FINISHED" not in op_result:
                raise RuntimeError("bpy.ops.clip.solve_camera did not finish: " + str(sorted(op_result)))
            if request.get("setup_scene") and obj.reconstruction.is_valid:
                bpy.ops.clip.setup_tracking_scene()
            payload = {
                "job_type": "solve",
                "clip_name": clip.name,
                "tracking_object": obj.name,
                "operator_result": sorted(str(r) for r in op_result),
                "reconstruction": {
                    "is_valid": bool(obj.reconstruction.is_valid),
                    "average_error": round(float(obj.reconstruction.average_error), 6),
                    "solved_camera_count": len(obj.reconstruction.cameras),
                },
                "camera": camera_summary(clip.tracking.camera),
                "counts": clip_counts(clip),
            }
finally:
    try:
        clip_user = getattr(space, "clip_user", None)
        if clip_user is not None and old_clip_frame is not None and hasattr(clip_user, "frame_current"):
            clip_user.frame_current = old_clip_frame
        if hasattr(space, "mode") and old_mode is not None:
            space.mode = old_mode
        if hasattr(space, "clip"):
            space.clip = old_clip
    except Exception:
        pass
    if area.type != old_type:
        area.type = old_type

output_blend = request.get("output_blend")
if output_blend:
    bpy.ops.wm.save_as_mainfile(filepath=output_blend)
    payload["output_blend"] = output_blend

write_status(result_path, payload)
write_status(
    progress_path,
    {
        "state": "succeeded",
        "steps_completed": payload.get("steps_completed", 1),
        "total_steps": payload.get("steps_completed", 1),
        "progress": 1.0,
    },
)
"""


def _monitor_job(job: Dict[str, Any]) -> None:
    proc = job["process"]
    job_dir = Path(job["job_directory"])
    progress_path = job_dir / "progress.json"
    result_path = job_dir / "result.json"
    stderr_path = job_dir / "stderr.log"
    timeout_secs = job.get("timeout_seconds", 300)
    try:
        exit_code = proc.wait(timeout=timeout_secs)
    except subprocess.TimeoutExpired:
        proc.kill()
        exit_code = proc.wait()
        with LOCK:
            job["state"] = "timed_out"
            job["exit_code"] = exit_code
            job["stderr_tail"] = _tail(stderr_path)
            _persist(job)
        return

    with LOCK:
        progress = _read_json(progress_path) or {}
        receipt = _read_json(result_path)
        job["exit_code"] = exit_code
        job["stderr_tail"] = _tail(stderr_path)
        job["progress"] = progress.get("progress", 1.0 if receipt else job.get("progress", 0.0))
        job["current_frame"] = progress.get("current_frame")
        job["steps_completed"] = progress.get("steps_completed", job.get("steps_completed", 0))
        job["total_steps"] = progress.get("total_steps", job.get("total_steps", 0))
        if job.get("cancel_requested"):
            job["state"] = "cancelled"
        elif exit_code == 0 and receipt is not None:
            job["state"] = "succeeded"
            job["progress"] = 1.0
            job["result"] = receipt
        else:
            job["state"] = "failed"
            job["error"] = "Worker exited with code {}".format(exit_code)
        _persist(job)


def _refresh_job(job: Dict[str, Any]) -> Dict[str, Any]:
    job_dir = Path(job["job_directory"])
    progress = _read_json(job_dir / "progress.json")
    if progress:
        for key in ("current_frame", "steps_completed", "total_steps", "progress"):
            if key in progress:
                job[key] = progress[key]
    return {key: value for key, value in job.items() if key not in ("process", "thread")}


def start_tracking_job(
    job_type: str,
    clip_name: str,
    frame_start: Optional[int] = None,
    frame_end: Optional[int] = None,
    direction: str = "forward",
    track_names: Optional[Iterable[str]] = None,
    tracking_object: Optional[str] = None,
    clear_existing: bool = False,
    setup_scene: bool = False,
    blend_filepath: Optional[str] = None,
    output_blend: Optional[str] = None,
    timeout_seconds: int = 300,
) -> Dict[str, Any]:
    """Launch an isolated background Blender worker for tracking or solving."""
    try:
        if job_type not in JOB_TYPES:
            return _fail("INVALID_JOB_TYPE", "job_type must be 'track' or 'solve'")
        if not isinstance(clip_name, str) or not clip_name.strip():
            return _fail("INVALID_CLIP_NAME", "clip_name must be a non-empty string")
        if direction not in TRACK_DIRECTIONS:
            return _fail("INVALID_DIRECTION", "direction must be 'forward' or 'backward'")
        if not _is_strict_int(timeout_seconds) or timeout_seconds < 5 or timeout_seconds > 3600:
            return _fail("INVALID_TIMEOUT", "timeout_seconds must be an integer between 5 and 3600")
        if job_type == "track" and (frame_start is None or frame_end is None):
            return _fail("INVALID_FRAME_RANGE", "frame_start and frame_end are required for track jobs")
        if blend_filepath is not None and not Path(blend_filepath).is_file():
            return _fail("BLEND_NOT_FOUND", "blend_filepath does not exist: {}".format(blend_filepath))

        with LOCK:
            active_count = sum(1 for entry in JOBS.values() if entry.get("state") in ACTIVE)
            if active_count >= MAX_JOBS:
                return _fail("TOO_MANY_JOBS", "Maximum active tracking jobs ({}) reached".format(MAX_JOBS))

        names = None
        if track_names is not None:
            if not isinstance(track_names, (list, tuple)) or not track_names:
                return _fail("INVALID_TRACK_NAMES", "track_names must be a non-empty list of track names")
            if any(not isinstance(n, str) or not n.strip() for n in track_names):
                return _fail("INVALID_TRACK_NAMES", "track_names entries must be non-empty strings")
            names = list(track_names)

        import bpy

        if blend_filepath is None:
            clip, err = _clip_by_name(bpy, clip_name)
            if err is not None:
                return err
            obj, obj_err = _tracking_object(clip, tracking_object)
            if obj_err is not None:
                return obj_err
            if job_type == "track":
                clip_start, clip_end = _clip_frame_bounds(clip)
                validated, range_err = validate_frame_range(clip_start, clip_end, frame_start, frame_end)
                if range_err is not None:
                    return range_err
                frame_start, frame_end = validated
                if frame_start == frame_end:
                    return _fail("INVALID_FRAME_RANGE", "Tracking range must span at least 2 frames")
                if names is not None:
                    missing = [n for n in names if n not in obj.tracks]
                    if missing:
                        return _fail("TRACK_NOT_FOUND", "Unknown track(s): {}".format(", ".join(sorted(missing))))
                elif len(obj.tracks) == 0:
                    return _fail("NO_TRACKS", "No tracks available to track on '{}:{}'".format(clip.name, obj.name))
            else:
                pre_err = _validate_solve_preconditions(clip, obj)
                if pre_err is not None:
                    return pre_err
        else:
            if job_type == "track":
                if (
                    not _is_strict_int(frame_start)
                    or not _is_strict_int(frame_end)
                    or int(frame_start) >= int(frame_end)
                ):
                    return _fail("INVALID_FRAME_RANGE", "frame_start must be less than frame_end")

        job_id = uuid.uuid4().hex[:12]
        job_dir = Path(tempfile.mkdtemp(prefix="blender_tracking_job_{}_".format(job_id)))
        source_blend = str(Path(blend_filepath).resolve()) if blend_filepath else str(job_dir / "snapshot.blend")
        if blend_filepath is None:
            # Preserve zero-user MovieClip datablocks in the detached snapshot
            # without permanently mutating the live clip's fake-user flag.
            saved_fake_user = bool(getattr(clip, "use_fake_user", False))
            try:
                clip.use_fake_user = True
                bpy.ops.wm.save_as_mainfile(filepath=source_blend, copy=True)
            finally:
                clip.use_fake_user = saved_fake_user

        if output_blend is None:
            out_blend_resolved = str(job_dir / "output.blend")
        else:
            out_blend_resolved = os.path.abspath(output_blend)

        worker_path = job_dir / "worker.py"
        request_path = job_dir / "request.json"
        stdout_path = job_dir / "stdout.log"
        stderr_path = job_dir / "stderr.log"
        worker_path.write_text(_worker_script(), encoding="utf-8")
        request_payload = {
            "job_id": job_id,
            "job_type": job_type,
            "job_directory": str(job_dir),
            "clip_name": clip_name,
            "tracking_object": tracking_object,
            "frame_start": frame_start,
            "frame_end": frame_end,
            "direction": direction,
            "track_names": names,
            "clear_existing": bool(clear_existing),
            "setup_scene": bool(setup_scene),
            "output_blend": out_blend_resolved,
        }
        request_path.write_text(json.dumps(request_payload, indent=2), encoding="utf-8")

        blender_exe = bpy.app.binary_path
        if not blender_exe or not Path(blender_exe).is_file():
            return _fail("BLENDER_BINARY_MISSING", "Unable to locate Blender executable for detached tracking worker")

        cmd = [
            blender_exe,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            source_blend,
            "--python",
            str(worker_path),
            "--",
            str(request_path),
        ]
        stdout_handle = open(stdout_path, "w", encoding="utf-8")
        stderr_handle = open(stderr_path, "w", encoding="utf-8")
        try:
            proc = subprocess.Popen(cmd, stdout=stdout_handle, stderr=stderr_handle)
        finally:
            stdout_handle.close()
            stderr_handle.close()

        total_steps = (int(frame_end) - int(frame_start)) if job_type == "track" else 1
        job: Dict[str, Any] = {
            "job_id": job_id,
            "job_type": job_type,
            "clip_name": clip_name,
            "tracking_object": tracking_object,
            "state": "running",
            "progress": 0.0,
            "current_frame": None,
            "steps_completed": 0,
            "total_steps": total_steps,
            "cancel_requested": False,
            "timeout_seconds": int(timeout_seconds),
            "job_directory": str(job_dir),
            "source_blend": source_blend,
            "output_blend": out_blend_resolved,
            "process": proc,
        }
        thread = threading.Thread(target=_monitor_job, args=(job,), daemon=True)
        job["thread"] = thread
        with LOCK:
            JOBS[job_id] = job
            visible = _persist(job)
        thread.start()
        return skill_success("Started {} job '{}'".format(job_type, job_id), job=visible)
    except Exception as exc:
        return skill_exception(exc, message="Failed to start tracking job")


def get_tracking_job(job_id: str) -> Dict[str, Any]:
    """Read progress, state, and result for a previously started tracking/solving job."""
    if not isinstance(job_id, str) or not job_id.strip():
        return _fail("INVALID_JOB_ID", "job_id must be a non-empty string")
    with LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return _fail("JOB_NOT_FOUND", "Unknown tracking job: {}".format(job_id), job_id=job_id)
        visible = _refresh_job(job)
    return skill_success("Tracking job '{}' is {}".format(job_id, visible["state"]), job=visible)


def cancel_tracking_job(job_id: str) -> Dict[str, Any]:
    """Cancel a running tracking/solving job and terminate its detached worker."""
    if not isinstance(job_id, str) or not job_id.strip():
        return _fail("INVALID_JOB_ID", "job_id must be a non-empty string")
    with LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return _fail("JOB_NOT_FOUND", "Unknown tracking job: {}".format(job_id), job_id=job_id)
        if job["state"] not in ACTIVE:
            visible = _refresh_job(job)
            return skill_success(
                "Tracking job '{}' is already terminal ({})".format(job_id, visible["state"]),
                job=visible,
                cancelled=False,
            )
        job["cancel_requested"] = True
        job["state"] = "cancelling"
        proc = job.get("process")
        _persist(job)
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3.0)
    with LOCK:
        if job.get("state") == "cancelling":
            job["state"] = "cancelled"
        visible = _persist(job)
    return skill_success("Cancelled tracking job '{}'".format(job_id), job=visible, cancelled=True)
