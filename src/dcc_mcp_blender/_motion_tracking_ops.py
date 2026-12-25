"""Deterministic Movie Clip Editor motion tracking, camera solving, and stabilization ops.

All mutating operations target explicit ``clip_name`` (and optional
``tracking_object`` / ``track_name``) identifiers rather than relying on the
active UI clip or selection.  Frame ranges are validated against the clip's
``[frame_start, frame_start + frame_duration - 1]`` range before calling any
Blender operator.  Read-only inspection (:func:`inspect_movie_clip`,
:func:`list_movie_clips`, :func:`list_tracking_tracks`,
:func:`get_stabilization_status`) works without starting a solve.
"""

from __future__ import annotations

import math
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

MOTION_MODELS = frozenset({"Perspective", "Affine", "LocRotScale", "LocScale", "LocRot", "Loc"})
PATTERN_MATCH_MODES = frozenset({"KEYFRAME", "PREV_FRAME"})
DISTORTION_MODELS = frozenset({"POLYNOMIAL", "DIVISION", "NUKE", "BROWN"})
TRACKING_SPEEDS = frozenset({"FASTEST", "DOUBLE", "REALTIME", "HALF", "QUARTER"})
CLEAN_ACTIONS = frozenset({"SELECT", "DELETE_TRACK", "DELETE_SEGMENTS"})
CAMERA_UNITS = frozenset({"PIXELS", "MILLIMETERS"})
STABILIZATION_FILTERS = frozenset({"NEAREST", "BILINEAR", "BICUBIC"})
FEATURE_PLACEMENTS = frozenset({"FRAME", "INSIDE_GPENCIL", "OUTSIDE_GPENCIL"})
TRACK_DIRECTIONS = frozenset({"forward", "backward"})

SETTINGS_BOOL_FIELDS = (
    "use_default_red_channel",
    "use_default_green_channel",
    "use_default_blue_channel",
    "use_default_brute",
    "use_default_mask",
    "use_default_normalization",
    "use_keyframe_selection",
    "use_tripod_solver",
    "refine_intrinsics_focal_length",
    "refine_intrinsics_principal_point",
    "refine_intrinsics_radial_distortion",
    "refine_intrinsics_tangential_distortion",
)
SETTINGS_INT_FIELDS = (
    "default_pattern_size",
    "default_search_size",
    "default_margin",
    "default_frames_limit",
    "clean_frames",
)
SETTINGS_FLOAT_FIELDS = (
    "default_correlation_min",
    "default_weight",
    "distance",
    "object_distance",
    "clean_error",
)
CAMERA_FLOAT_FIELDS = (
    "focal_length",
    "focal_length_pixels",
    "sensor_width",
    "pixel_aspect",
    "k1",
    "k2",
    "k3",
    "division_k1",
    "division_k2",
    "nuke_k1",
    "nuke_k2",
    "nuke_p1",
    "nuke_p2",
    "brown_k1",
    "brown_k2",
    "brown_k3",
    "brown_k4",
    "brown_p1",
    "brown_p2",
)

_SEQ_FRAME_RE = re.compile(r"^(.*?)(\d+)(\.[^./\\]+)$")


def _fail(code: str, message: str, **details: Any) -> Dict[str, Any]:
    return skill_error(message, error=code, code=code, **details)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_xy(value: Any, name: str = "co") -> Tuple[Optional[Tuple[float, float]], Optional[Dict[str, Any]]]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None, _fail("INVALID_COORDINATE", "{} must be a 2-element [x, y] list".format(name))
    x, y = value[0], value[1]
    if not _is_finite_number(x) or not _is_finite_number(y):
        return None, _fail("INVALID_COORDINATE", "{} values must be finite numbers".format(name))
    return (float(x), float(y)), None


def _resolve_clip_path(filepath: str, base_directory: str = "") -> str:
    text = filepath.strip() if isinstance(filepath, str) else ""
    if not text:
        return ""
    if text.startswith("//") and base_directory:
        return str(Path(base_directory) / text[2:])
    return text


def detect_missing_sequence_frames(
    filepath: str,
    frame_start: int,
    frame_duration: int,
    *,
    source_type: str = "SEQUENCE",
    frame_offset: int = 0,
) -> Dict[str, Any]:
    """Scan disk for missing frames in an image sequence or missing movie file.

    Pure Python helper safe to call outside Blender for unit testing.
    """
    if not filepath:
        return {
            "source_exists": False,
            "missing_frames": [],
            "missing_frame_count": 0,
            "checked_frames": 0,
        }
    path = Path(filepath)
    if source_type != "SEQUENCE":
        exists = path.is_file()
        return {
            "source_exists": exists,
            "missing_frames": [] if exists else [int(frame_start)],
            "missing_frame_count": 0 if exists else 1,
            "checked_frames": 1,
        }

    match = _SEQ_FRAME_RE.match(path.name)
    if not match:
        exists = path.is_file()
        return {
            "source_exists": exists,
            "missing_frames": [] if exists else [int(frame_start)],
            "missing_frame_count": 0 if exists else 1,
            "checked_frames": 1,
        }

    prefix, digits, suffix = match.groups()
    width = len(digits)
    first_index = int(digits) + int(frame_offset)
    parent = path.parent
    total = max(0, int(frame_duration))
    # Cap check length so pathological metadata cannot stall a read-only call.
    check_limit = min(total, 10000)
    missing: List[int] = []
    for offset in range(check_limit):
        seq_idx = first_index + offset
        clip_frame = int(frame_start) + offset
        candidate = parent / "{}{:0{}d}{}".format(prefix, seq_idx, width, suffix)
        if not candidate.is_file():
            missing.append(clip_frame)
    first_candidate = parent / "{}{:0{}d}{}".format(prefix, first_index, width, suffix) if check_limit > 0 else path
    return {
        "source_exists": first_candidate.is_file(),
        "missing_frames": missing,
        "missing_frame_count": len(missing),
        "checked_frames": check_limit,
    }


def _clip_frame_bounds(clip: Any) -> Tuple[int, int]:
    start = int(getattr(clip, "frame_start", 1))
    duration = max(0, int(getattr(clip, "frame_duration", 0)))
    if duration <= 0:
        return start, start
    return start, start + duration - 1


def _scene_to_clip_frame(clip: Any, scene_frame: int) -> int:
    """Convert a global scene frame to Blender's 1-based clip-local frame.

    Blender stores ``MovieTrackingMarker.frame``, ``keyframe_a/b``, and
    ``anchor_frame`` in clip-local space relative to ``clip.frame_start``
    (``frame_offset`` only shifts which footage file index is loaded).
    """
    return int(scene_frame) - int(getattr(clip, "frame_start", 1)) + 1


def _clip_to_scene_frame(clip: Any, clip_frame: int) -> int:
    """Convert a 1-based clip-local frame to the global scene frame."""
    return int(clip_frame) + int(getattr(clip, "frame_start", 1)) - 1


def _validate_solve_preconditions(clip: Any, obj: Any) -> Optional[Dict[str, Any]]:
    settings = getattr(clip.tracking, "settings", None)
    use_tripod = bool(getattr(settings, "use_tripod_solver", False))
    use_auto_kf = bool(getattr(settings, "use_keyframe_selection", False))
    if len(obj.tracks) < 8 and not use_tripod:
        return _fail(
            "INSUFFICIENT_TRACKS",
            "Camera/object solve requires at least 8 tracks (or tripod solver); found {}".format(len(obj.tracks)),
            track_count=len(obj.tracks),
        )
    if not use_tripod and not use_auto_kf:
        duration = max(0, int(getattr(clip, "frame_duration", 0)))
        local_ka = int(getattr(obj, "keyframe_a", 1))
        local_kb = int(getattr(obj, "keyframe_b", 1))
        if local_ka < 1 or local_kb < 1 or local_ka > duration or local_kb > duration or local_ka == local_kb:
            clip_start, clip_end = _clip_frame_bounds(clip)
            return _fail(
                "INVALID_SOLVER_KEYFRAMES",
                "Solver keyframes ({}, {}) must be distinct frames within [{}, {}]".format(
                    _clip_to_scene_frame(clip, local_ka),
                    _clip_to_scene_frame(clip, local_kb),
                    clip_start,
                    clip_end,
                ),
            )
    return None


def validate_frame_range(
    clip_start: int,
    clip_end: int,
    frame_start: Any,
    frame_end: Any,
) -> Tuple[Optional[Tuple[int, int]], Optional[Dict[str, Any]]]:
    """Validate an inclusive ``[frame_start, frame_end]`` range against clip bounds."""
    if not _is_strict_int(frame_start) or not _is_strict_int(frame_end):
        return None, _fail("INVALID_FRAME_RANGE", "frame_start and frame_end must be integers")
    start = int(frame_start)
    end = int(frame_end)
    if start > end:
        return None, _fail(
            "INVALID_FRAME_RANGE",
            "frame_start ({}) must be less than or equal to frame_end ({})".format(start, end),
        )
    if start < clip_start or end > clip_end:
        return None, _fail(
            "FRAME_OUT_OF_RANGE",
            "Requested frame range [{}, {}] is outside clip bounds [{}, {}]".format(start, end, clip_start, clip_end),
            clip_frame_start=clip_start,
            clip_frame_end=clip_end,
            requested_start=start,
            requested_end=end,
        )
    return (start, end), None


def _validate_single_frame(clip: Any, frame: Any) -> Tuple[Optional[int], Optional[Dict[str, Any]]]:
    if not _is_strict_int(frame):
        return None, _fail("INVALID_FRAME", "frame must be an integer")
    clip_start, clip_end = _clip_frame_bounds(clip)
    f = int(frame)
    if f < clip_start or f > clip_end:
        return None, _fail(
            "FRAME_OUT_OF_RANGE",
            "Frame {} is outside clip bounds [{}, {}]".format(f, clip_start, clip_end),
            clip_frame_start=clip_start,
            clip_frame_end=clip_end,
            frame=f,
        )
    return f, None


def _clip_by_name(bpy: Any, clip_name: Any) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    if not isinstance(clip_name, str) or not clip_name.strip():
        return None, _fail("INVALID_CLIP_NAME", "clip_name must be a non-empty string")
    clip = bpy.data.movieclips.get(clip_name)
    if clip is None:
        return None, _fail("CLIP_NOT_FOUND", "Unknown movie clip: {}".format(clip_name), clip_name=clip_name)
    return clip, None


def _tracking_object(
    clip: Any, tracking_object: Optional[str] = None
) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    objects = clip.tracking.objects
    if tracking_object is None or (isinstance(tracking_object, str) and not tracking_object.strip()):
        for obj in objects:
            if getattr(obj, "is_camera", False):
                return obj, None
        if len(objects) > 0:
            return objects[0], None
        return None, _fail("TRACKING_OBJECT_NOT_FOUND", "Clip exposes no tracking objects")
    for obj in objects:
        if obj.name == tracking_object:
            return obj, None
    return None, _fail(
        "TRACKING_OBJECT_NOT_FOUND",
        "Unknown tracking object: {}".format(tracking_object),
        tracking_object=tracking_object,
    )


def _find_track(obj: Any, track_name: Any) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    if not isinstance(track_name, str) or not track_name.strip():
        return None, _fail("INVALID_TRACK_NAME", "track_name must be a non-empty string")
    track = obj.tracks.get(track_name)
    if track is None:
        return None, _fail("TRACK_NOT_FOUND", "Unknown track: {}".format(track_name), track_name=track_name)
    return track, None


def _marker_to_dict(marker: Any, clip: Optional[Any] = None) -> Dict[str, Any]:
    co = getattr(marker, "co", (0.0, 0.0))
    raw_frame = int(marker.frame)
    scene_frame = _clip_to_scene_frame(clip, raw_frame) if clip is not None else raw_frame
    return {
        "frame": scene_frame,
        "co": [round(float(co[0]), 6), round(float(co[1]), 6)],
        "mute": bool(getattr(marker, "mute", False)),
        "is_keyed": bool(getattr(marker, "is_keyed", False)),
    }


def _track_to_dict(
    track: Any,
    *,
    clip: Optional[Any] = None,
    include_markers: bool = False,
    frame_start: Optional[int] = None,
    frame_end: Optional[int] = None,
) -> Dict[str, Any]:
    markers = list(getattr(track, "markers", ()))

    def _to_scene(m: Any) -> int:
        return _clip_to_scene_frame(clip, int(m.frame)) if clip is not None else int(m.frame)

    filtered = [
        m
        for m in markers
        if (frame_start is None or _to_scene(m) >= frame_start) and (frame_end is None or _to_scene(m) <= frame_end)
    ]
    frames = [_to_scene(m) for m in markers]
    muted_count = sum(1 for m in markers if getattr(m, "mute", False))
    keyed_count = sum(1 for m in markers if getattr(m, "is_keyed", False))
    has_bundle = bool(getattr(track, "has_bundle", False))
    bundle = None
    if has_bundle:
        raw_bundle = getattr(track, "bundle", (0.0, 0.0, 0.0))
        bundle = [round(float(raw_bundle[0]), 6), round(float(raw_bundle[1]), 6), round(float(raw_bundle[2]), 6)]
    data: Dict[str, Any] = {
        "name": track.name,
        "motion_model": str(getattr(track, "motion_model", "")),
        "pattern_match": str(getattr(track, "pattern_match", "")),
        "weight": round(float(getattr(track, "weight", 1.0)), 6),
        "average_error": round(float(getattr(track, "average_error", 0.0)), 6),
        "hide": bool(getattr(track, "hide", False)),
        "lock": bool(getattr(track, "lock", False)),
        "has_bundle": has_bundle,
        "bundle": bundle,
        "marker_count": len(markers),
        "muted_marker_count": muted_count,
        "keyed_marker_count": keyed_count,
        "first_frame": min(frames) if frames else None,
        "last_frame": max(frames) if frames else None,
    }
    if include_markers:
        data["markers"] = [_marker_to_dict(m, clip=clip) for m in sorted(filtered, key=_to_scene)]
    return data


def _camera_summary(camera: Any) -> Dict[str, Any]:
    pp = getattr(camera, "principal_point", (0.0, 0.0))
    return {
        "distortion_model": str(getattr(camera, "distortion_model", "")),
        "units": str(getattr(camera, "units", "")),
        "focal_length": round(float(getattr(camera, "focal_length", 0.0)), 6),
        "focal_length_pixels": round(float(getattr(camera, "focal_length_pixels", 0.0)), 6),
        "sensor_width": round(float(getattr(camera, "sensor_width", 0.0)), 6),
        "pixel_aspect": round(float(getattr(camera, "pixel_aspect", 1.0)), 6),
        "principal_point": [round(float(pp[0]), 6), round(float(pp[1]), 6)],
        "k1": round(float(getattr(camera, "k1", 0.0)), 6),
        "k2": round(float(getattr(camera, "k2", 0.0)), 6),
        "k3": round(float(getattr(camera, "k3", 0.0)), 6),
        "division_k1": round(float(getattr(camera, "division_k1", 0.0)), 6),
        "division_k2": round(float(getattr(camera, "division_k2", 0.0)), 6),
        "nuke_k1": round(float(getattr(camera, "nuke_k1", 0.0)), 6),
        "nuke_k2": round(float(getattr(camera, "nuke_k2", 0.0)), 6),
        "nuke_p1": round(float(getattr(camera, "nuke_p1", 0.0)), 6),
        "nuke_p2": round(float(getattr(camera, "nuke_p2", 0.0)), 6),
        "brown_k1": round(float(getattr(camera, "brown_k1", 0.0)), 6),
        "brown_k2": round(float(getattr(camera, "brown_k2", 0.0)), 6),
        "brown_k3": round(float(getattr(camera, "brown_k3", 0.0)), 6),
        "brown_k4": round(float(getattr(camera, "brown_k4", 0.0)), 6),
        "brown_p1": round(float(getattr(camera, "brown_p1", 0.0)), 6),
        "brown_p2": round(float(getattr(camera, "brown_p2", 0.0)), 6),
    }


def _settings_summary(settings: Any) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "default_motion_model": str(getattr(settings, "default_motion_model", "")),
        "default_pattern_match": str(getattr(settings, "default_pattern_match", "")),
        "speed": str(getattr(settings, "speed", "")),
        "clean_action": str(getattr(settings, "clean_action", "")),
    }
    for field in SETTINGS_BOOL_FIELDS:
        if hasattr(settings, field):
            data[field] = bool(getattr(settings, field))
    for field in SETTINGS_INT_FIELDS:
        if hasattr(settings, field):
            data[field] = int(getattr(settings, field))
    for field in SETTINGS_FLOAT_FIELDS:
        if hasattr(settings, field):
            data[field] = round(float(getattr(settings, field)), 6)
    return data


def _reconstruction_summary(recon: Any) -> Dict[str, Any]:
    cameras = getattr(recon, "cameras", ())
    return {
        "is_valid": bool(getattr(recon, "is_valid", False)),
        "average_error": round(float(getattr(recon, "average_error", 0.0)), 6),
        "solved_camera_count": len(cameras),
    }


def _stabilization_summary(stab: Any, clip: Optional[Any] = None) -> Dict[str, Any]:
    target_pos = getattr(stab, "target_position", (0.0, 0.0))
    raw_anchor = int(getattr(stab, "anchor_frame", 1))
    anchor_frame = _clip_to_scene_frame(clip, raw_anchor) if clip is not None else raw_anchor
    return {
        "use_2d_stabilization": bool(getattr(stab, "use_2d_stabilization", False)),
        "use_autoscale": bool(getattr(stab, "use_autoscale", False)),
        "use_stabilize_rotation": bool(getattr(stab, "use_stabilize_rotation", False)),
        "use_stabilize_scale": bool(getattr(stab, "use_stabilize_scale", False)),
        "anchor_frame": anchor_frame,
        "filter_type": str(getattr(stab, "filter_type", "BILINEAR")),
        "influence_location": round(float(getattr(stab, "influence_location", 1.0)), 6),
        "influence_rotation": round(float(getattr(stab, "influence_rotation", 1.0)), 6),
        "influence_scale": round(float(getattr(stab, "influence_scale", 1.0)), 6),
        "scale_max": round(float(getattr(stab, "scale_max", 2.0)), 6),
        "target_position": [round(float(target_pos[0]), 6), round(float(target_pos[1]), 6)],
        "target_rotation": round(float(getattr(stab, "target_rotation", 0.0)), 6),
        "target_scale": round(float(getattr(stab, "target_scale", 1.0)), 6),
        "location_tracks": [t.name for t in getattr(stab, "tracks", ())],
        "rotation_tracks": [t.name for t in getattr(stab, "rotation_tracks", ())],
    }


def _clip_counts(clip: Any) -> Dict[str, int]:
    track_count = 0
    marker_count = 0
    muted_count = 0
    keyed_count = 0
    bundle_count = 0
    for obj in clip.tracking.objects:
        for track in obj.tracks:
            track_count += 1
            if getattr(track, "has_bundle", False):
                bundle_count += 1
            for marker in track.markers:
                marker_count += 1
                if getattr(marker, "mute", False):
                    muted_count += 1
                if getattr(marker, "is_keyed", False):
                    keyed_count += 1
    return {
        "tracking_object_count": len(clip.tracking.objects),
        "track_count": track_count,
        "marker_count": marker_count,
        "muted_marker_count": muted_count,
        "keyed_marker_count": keyed_count,
        "bundle_count": bundle_count,
    }


def _clip_base_dir(bpy: Any) -> str:
    blend_path = getattr(getattr(bpy, "data", None), "filepath", "") or ""
    return str(Path(blend_path).parent) if blend_path else ""


def _clip_summary(
    bpy: Any,
    clip: Any,
    *,
    include_tracks: bool = False,
    include_markers: bool = False,
    frame_start: Optional[int] = None,
    frame_end: Optional[int] = None,
) -> Dict[str, Any]:
    clip_start, clip_end = _clip_frame_bounds(clip)
    raw_path = str(getattr(clip, "filepath", ""))
    resolved = _resolve_clip_path(raw_path, _clip_base_dir(bpy))
    source_type = str(getattr(clip, "source", "MOVIE"))
    frame_offset = int(getattr(clip, "frame_offset", 0))
    missing_info = detect_missing_sequence_frames(
        resolved,
        clip_start,
        int(getattr(clip, "frame_duration", 0)),
        source_type=source_type,
        frame_offset=frame_offset,
    )
    size = getattr(clip, "size", (0, 0))
    data: Dict[str, Any] = {
        "name": clip.name,
        "filepath": raw_path,
        "resolved_filepath": resolved,
        "source": source_type,
        "size": [int(size[0]), int(size[1])],
        "frame_start": clip_start,
        "frame_end": clip_end,
        "frame_duration": int(getattr(clip, "frame_duration", 0)),
        "frame_offset": frame_offset,
        "fps": round(float(getattr(clip, "fps", 0.0)), 6),
        "is_missing": bool(getattr(clip, "is_missing", False)) or not missing_info["source_exists"],
        "missing_frames": missing_info["missing_frames"],
        "missing_frame_count": missing_info["missing_frame_count"],
        "counts": _clip_counts(clip),
        "camera": _camera_summary(clip.tracking.camera),
        "settings": _settings_summary(clip.tracking.settings),
        "reconstruction": _reconstruction_summary(clip.tracking.reconstruction),
        "stabilization": _stabilization_summary(clip.tracking.stabilization, clip=clip),
        "tracking_objects": [
            {
                "name": obj.name,
                "is_camera": bool(getattr(obj, "is_camera", False)),
                "scale": round(float(getattr(obj, "scale", 1.0)), 6),
                "keyframe_a": _clip_to_scene_frame(clip, int(getattr(obj, "keyframe_a", 1))),
                "keyframe_b": _clip_to_scene_frame(clip, int(getattr(obj, "keyframe_b", 1))),
                "track_count": len(obj.tracks),
                "reconstruction": _reconstruction_summary(obj.reconstruction),
            }
            for obj in clip.tracking.objects
        ],
        "blender_version": list(bpy.app.version),
    }
    if include_tracks:
        tracks_by_obj: Dict[str, List[Dict[str, Any]]] = {}
        for obj in clip.tracking.objects:
            tracks_by_obj[obj.name] = [
                _track_to_dict(
                    t,
                    clip=clip,
                    include_markers=include_markers,
                    frame_start=frame_start,
                    frame_end=frame_end,
                )
                for t in sorted(obj.tracks, key=lambda tr: tr.name)
            ]
        data["tracks_by_object"] = tracks_by_obj
    return data


@contextmanager
def _clip_editor_context(bpy: Any, clip: Any, *, mode: str = "TRACKING", frame: Optional[int] = None):
    """Temporarily ensure a ``CLIP_EDITOR`` area synced to ``clip`` and ``frame``."""
    window = getattr(bpy.context, "window", None)
    if window is None or getattr(window, "screen", None) is None or not window.screen.areas:
        raise RuntimeError("No Blender window/screen area is available for CLIP_EDITOR operator context")
    screen = window.screen
    area = next((a for a in screen.areas if a.type == "CLIP_EDITOR"), screen.areas[0])
    old_type = area.type
    old_clip = None
    old_mode = None
    old_clip_frame = None
    if old_type != "CLIP_EDITOR":
        area.type = "CLIP_EDITOR"
    try:
        space = area.spaces.active
        old_clip = getattr(space, "clip", None)
        old_mode = getattr(space, "mode", None)
        clip_user = getattr(space, "clip_user", None)
        if clip_user is not None and hasattr(clip_user, "frame_current"):
            old_clip_frame = int(clip_user.frame_current)
        space.clip = clip
        if hasattr(space, "mode"):
            space.mode = mode
        if clip_user is not None and hasattr(clip_user, "frame_current"):
            target_frame = int(frame) if frame is not None else int(bpy.context.scene.frame_current)
            clip_user.frame_current = target_frame
        region = next((r for r in area.regions if r.type == "WINDOW"), area.regions[-1])
        with bpy.context.temp_override(window=window, screen=screen, area=area, region=region, space_data=space):
            yield space
    finally:
        try:
            space = area.spaces.active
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


def _set_active_tracking_object(clip: Any, obj: Any) -> None:
    for idx, candidate in enumerate(clip.tracking.objects):
        if candidate == obj:
            clip.tracking.active_object_index = idx
            return


def load_movie_clip(
    filepath: str,
    clip_name: Optional[str] = None,
    frame_start: Optional[int] = None,
    check_existing: bool = False,
) -> Dict[str, Any]:
    """Load an explicit movie file or image sequence into ``bpy.data.movieclips``."""
    try:
        if not isinstance(filepath, str) or not filepath.strip():
            return _fail("INVALID_PATH", "filepath must be a non-empty string")
        import bpy

        resolved = _resolve_clip_path(filepath, _clip_base_dir(bpy))
        expanded = os.path.abspath(os.path.expanduser(resolved))
        if not Path(expanded).is_file():
            return _fail("SOURCE_NOT_FOUND", "Movie clip source does not exist: {}".format(expanded), filepath=expanded)

        if frame_start is not None and not _is_strict_int(frame_start):
            return _fail("INVALID_FRAME", "frame_start must be an integer")

        if clip_name is not None:
            if not isinstance(clip_name, str) or not clip_name.strip():
                return _fail("INVALID_CLIP_NAME", "clip_name must be a non-empty string")
            if clip_name in bpy.data.movieclips and not check_existing:
                return _fail("CLIP_EXISTS", "Movie clip already exists: {}".format(clip_name), clip_name=clip_name)

        clip = bpy.data.movieclips.load(expanded, check_existing=bool(check_existing))
        if clip_name and clip.name != clip_name:
            clip.name = clip_name
        if frame_start is not None:
            clip.frame_start = int(frame_start)
        summary = _clip_summary(bpy, clip, include_tracks=False)
        return skill_success("Loaded movie clip '{}'".format(clip.name), clip=summary)
    except Exception as exc:
        return skill_exception(exc, message="Failed to load movie clip")


def list_movie_clips() -> Dict[str, Any]:
    """Read-only inventory of all movie clips in the current Blender session."""
    try:
        import bpy

        clips = []
        for clip in sorted(bpy.data.movieclips, key=lambda c: c.name):
            clip_start, clip_end = _clip_frame_bounds(clip)
            clips.append(
                {
                    "name": clip.name,
                    "filepath": str(getattr(clip, "filepath", "")),
                    "source": str(getattr(clip, "source", "")),
                    "size": [int(clip.size[0]), int(clip.size[1])],
                    "frame_start": clip_start,
                    "frame_end": clip_end,
                    "frame_duration": int(getattr(clip, "frame_duration", 0)),
                    "fps": round(float(getattr(clip, "fps", 0.0)), 6),
                    "counts": _clip_counts(clip),
                    "reconstruction": _reconstruction_summary(clip.tracking.reconstruction),
                }
            )
        return skill_success("Found {} movie clip(s)".format(len(clips)), count=len(clips), clips=clips)
    except Exception as exc:
        return skill_exception(exc, message="Failed to list movie clips")


def inspect_movie_clip(
    clip_name: str,
    include_tracks: bool = True,
    include_markers: bool = False,
    frame_start: Optional[int] = None,
    frame_end: Optional[int] = None,
) -> Dict[str, Any]:
    """Read-only diagnostic summary of a movie clip without running a solve."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        if frame_start is not None or frame_end is not None:
            clip_start, clip_end = _clip_frame_bounds(clip)
            lo = clip_start if frame_start is None else frame_start
            hi = clip_end if frame_end is None else frame_end
            validated, range_err = validate_frame_range(clip_start, clip_end, lo, hi)
            if range_err is not None:
                return range_err
            frame_start, frame_end = validated
        summary = _clip_summary(
            bpy,
            clip,
            include_tracks=bool(include_tracks),
            include_markers=bool(include_markers),
            frame_start=frame_start,
            frame_end=frame_end,
        )
        return skill_success("Inspected movie clip '{}'".format(clip.name), clip=summary)
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect movie clip")


def reload_movie_clip(clip_name: str) -> Dict[str, Any]:
    """Reload movie clip footage from disk and report updated frame diagnostics."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        with _clip_editor_context(bpy, clip):
            bpy.ops.clip.reload()
        summary = _clip_summary(bpy, clip, include_tracks=False)
        return skill_success("Reloaded movie clip '{}'".format(clip.name), clip=summary)
    except Exception as exc:
        return skill_exception(exc, message="Failed to reload movie clip")


def remove_movie_clip(clip_name: str) -> Dict[str, Any]:
    """Delete an explicit movie clip datablock."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        bpy.data.movieclips.remove(clip)
        return skill_success("Removed movie clip '{}'".format(clip_name), clip_name=clip_name, removed=True)
    except Exception as exc:
        return skill_exception(exc, message="Failed to remove movie clip")


def add_tracking_track(
    clip_name: str,
    track_name: str,
    frame: int,
    co: Sequence[float],
    tracking_object: Optional[str] = None,
    motion_model: Optional[str] = None,
    pattern_match: Optional[str] = None,
    pattern_size: Optional[int] = None,
    search_size: Optional[int] = None,
    weight: Optional[float] = None,
) -> Dict[str, Any]:
    """Create a named tracking track and marker at a validated frame."""
    try:
        if not isinstance(track_name, str) or not track_name.strip():
            return _fail("INVALID_TRACK_NAME", "track_name must be a non-empty string")
        xy, xy_err = _validate_xy(co, "co")
        if xy_err is not None:
            return xy_err
        if motion_model is not None and motion_model not in MOTION_MODELS:
            return _fail("INVALID_MOTION_MODEL", "Unsupported motion_model: {}".format(motion_model))
        if pattern_match is not None and pattern_match not in PATTERN_MATCH_MODES:
            return _fail("INVALID_PATTERN_MATCH", "Unsupported pattern_match: {}".format(pattern_match))
        if weight is not None and (not _is_finite_number(weight) or float(weight) < 0.0 or float(weight) > 1.0):
            return _fail("INVALID_WEIGHT", "weight must be a finite number in [0, 1]")
        if pattern_size is not None and (not _is_strict_int(pattern_size) or pattern_size < 3):
            return _fail("INVALID_PATTERN_SIZE", "pattern_size must be an integer >= 3")
        if search_size is not None and (not _is_strict_int(search_size) or search_size < 3):
            return _fail("INVALID_SEARCH_SIZE", "search_size must be an integer >= 3")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        f, f_err = _validate_single_frame(clip, frame)
        if f_err is not None:
            return f_err
        if track_name in obj.tracks:
            return _fail("TRACK_EXISTS", "Track '{}' already exists on '{}'".format(track_name, obj.name))

        local_f = _scene_to_clip_frame(clip, f)
        track = obj.tracks.new(name=track_name, frame=local_f)
        marker = track.markers.find_frame(local_f, exact=True)
        if marker is None:
            marker = track.markers.insert_frame(local_f, co=xy)
        else:
            marker.co = xy
        marker.is_keyed = True
        if motion_model is not None:
            track.motion_model = motion_model
        if pattern_match is not None:
            track.pattern_match = pattern_match
        if weight is not None:
            track.weight = float(weight)
        width = max(1.0, float(clip.size[0]))
        height = max(1.0, float(clip.size[1]))
        if pattern_size is not None:
            half_x = float(pattern_size) / width * 0.5
            half_y = float(pattern_size) / height * 0.5
            marker.pattern_corners = ((-half_x, -half_y), (half_x, -half_y), (half_x, half_y), (-half_x, half_y))
        if search_size is not None:
            half_sx = float(search_size) / width * 0.5
            half_sy = float(search_size) / height * 0.5
            marker.search_min = (-half_sx, -half_sy)
            marker.search_max = (half_sx, half_sy)

        return skill_success(
            "Created tracking track '{}' at frame {}".format(track.name, f),
            clip_name=clip.name,
            tracking_object=obj.name,
            track=_track_to_dict(track, clip=clip, include_markers=True),
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to create tracking track")


def set_tracking_marker(
    clip_name: str,
    track_name: str,
    frame: int,
    co: Optional[Sequence[float]] = None,
    mute: Optional[bool] = None,
    is_keyed: Optional[bool] = None,
    tracking_object: Optional[str] = None,
) -> Dict[str, Any]:
    """Create or update a marker on an existing track at a validated frame."""
    try:
        xy = None
        if co is not None:
            xy, xy_err = _validate_xy(co, "co")
            if xy_err is not None:
                return xy_err
        if mute is not None and not isinstance(mute, bool):
            return _fail("INVALID_MUTE", "mute must be a boolean")
        if is_keyed is not None and not isinstance(is_keyed, bool):
            return _fail("INVALID_KEYED", "is_keyed must be a boolean")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        track, t_err = _find_track(obj, track_name)
        if t_err is not None:
            return t_err
        f, f_err = _validate_single_frame(clip, frame)
        if f_err is not None:
            return f_err

        local_f = _scene_to_clip_frame(clip, f)
        marker = track.markers.find_frame(local_f, exact=True)
        created = False
        if marker is None:
            if xy is None:
                return _fail("INVALID_COORDINATE", "co is required when inserting a new marker at frame {}".format(f))
            marker = track.markers.insert_frame(local_f, co=xy)
            created = True
        elif xy is not None:
            marker.co = xy
        if mute is not None:
            marker.mute = mute
        if is_keyed is not None:
            marker.is_keyed = is_keyed

        return skill_success(
            "{} marker on '{}' at frame {}".format("Inserted" if created else "Updated", track.name, f),
            clip_name=clip.name,
            tracking_object=obj.name,
            track_name=track.name,
            created=created,
            marker=_marker_to_dict(marker, clip=clip),
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to set tracking marker")


def mute_tracking_markers(
    clip_name: str,
    track_name: str,
    mute: bool = True,
    frame_start: Optional[int] = None,
    frame_end: Optional[int] = None,
    tracking_object: Optional[str] = None,
) -> Dict[str, Any]:
    """Mute or unmute markers on a track over an optional bounded frame range."""
    try:
        if not isinstance(mute, bool):
            return _fail("INVALID_MUTE", "mute must be a boolean")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        track, t_err = _find_track(obj, track_name)
        if t_err is not None:
            return t_err

        clip_start, clip_end = _clip_frame_bounds(clip)
        if frame_start is not None or frame_end is not None:
            lo = clip_start if frame_start is None else frame_start
            hi = clip_end if frame_end is None else frame_end
            validated, range_err = validate_frame_range(clip_start, clip_end, lo, hi)
            if range_err is not None:
                return range_err
            lo, hi = validated
        else:
            lo, hi = clip_start, clip_end

        local_lo = _scene_to_clip_frame(clip, lo)
        local_hi = _scene_to_clip_frame(clip, hi)
        updated = 0
        for marker in track.markers:
            if local_lo <= int(marker.frame) <= local_hi:
                marker.mute = mute
                updated += 1

        return skill_success(
            "{} {} marker(s) on '{}' in [{}, {}]".format("Muted" if mute else "Unmuted", updated, track.name, lo, hi),
            clip_name=clip.name,
            tracking_object=obj.name,
            track_name=track.name,
            mute=mute,
            updated_count=updated,
            frame_start=lo,
            frame_end=hi,
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to mute tracking markers")


def delete_tracking_marker(
    clip_name: str,
    track_name: str,
    frame: Optional[int] = None,
    delete_track: bool = False,
    tracking_object: Optional[str] = None,
) -> Dict[str, Any]:
    """Delete one marker at ``frame`` or remove the entire named track."""
    try:
        if not isinstance(delete_track, bool):
            return _fail("INVALID_FLAG", "delete_track must be a boolean")
        if not delete_track and frame is None:
            return _fail("MISSING_FRAME", "Specify frame or set delete_track=True")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        track, t_err = _find_track(obj, track_name)
        if t_err is not None:
            return t_err

        if delete_track:
            obj.tracks.remove(track)
            return skill_success(
                "Deleted tracking track '{}'".format(track_name),
                clip_name=clip.name,
                tracking_object=obj.name,
                track_name=track_name,
                deleted_track=True,
                counts=_clip_counts(clip),
            )

        f, f_err = _validate_single_frame(clip, frame)
        if f_err is not None:
            return f_err
        local_f = _scene_to_clip_frame(clip, f)
        marker = track.markers.find_frame(local_f, exact=True)
        if marker is None:
            return _fail("MARKER_NOT_FOUND", "No marker on '{}' at frame {}".format(track.name, f), frame=f)
        track.markers.delete_frame(local_f)
        return skill_success(
            "Deleted marker on '{}' at frame {}".format(track.name, f),
            clip_name=clip.name,
            tracking_object=obj.name,
            track_name=track.name,
            frame=f,
            deleted_track=False,
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to delete tracking marker")


def list_tracking_tracks(
    clip_name: str,
    tracking_object: Optional[str] = None,
    include_markers: bool = False,
    frame_start: Optional[int] = None,
    frame_end: Optional[int] = None,
) -> Dict[str, Any]:
    """Read-only listing of tracks and optional markers for a tracking object."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        if frame_start is not None or frame_end is not None:
            clip_start, clip_end = _clip_frame_bounds(clip)
            lo = clip_start if frame_start is None else frame_start
            hi = clip_end if frame_end is None else frame_end
            validated, range_err = validate_frame_range(clip_start, clip_end, lo, hi)
            if range_err is not None:
                return range_err
            frame_start, frame_end = validated
        tracks = [
            _track_to_dict(
                t,
                clip=clip,
                include_markers=bool(include_markers),
                frame_start=frame_start,
                frame_end=frame_end,
            )
            for t in sorted(obj.tracks, key=lambda tr: tr.name)
        ]
        return skill_success(
            "Listed {} track(s) on '{}:{}'".format(len(tracks), clip.name, obj.name),
            clip_name=clip.name,
            tracking_object=obj.name,
            track_count=len(tracks),
            tracks=tracks,
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to list tracking tracks")


def configure_tracking_settings(
    clip_name: str,
    settings: Optional[Dict[str, Any]] = None,
    camera: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate and apply ``MovieTrackingSettings`` and ``MovieTrackingCamera`` fields."""
    try:
        if settings is not None and not isinstance(settings, dict):
            return _fail("INVALID_SETTINGS", "settings must be an object")
        if camera is not None and not isinstance(camera, dict):
            return _fail("INVALID_CAMERA", "camera must be an object")
        settings_in = settings or {}
        camera_in = camera or {}

        # Validate enums and numeric types before mutating the clip.
        if "default_motion_model" in settings_in and settings_in["default_motion_model"] not in MOTION_MODELS:
            return _fail("INVALID_MOTION_MODEL", "Unsupported default_motion_model")
        if "default_pattern_match" in settings_in and settings_in["default_pattern_match"] not in PATTERN_MATCH_MODES:
            return _fail("INVALID_PATTERN_MATCH", "Unsupported default_pattern_match")
        if "speed" in settings_in and settings_in["speed"] not in TRACKING_SPEEDS:
            return _fail("INVALID_SPEED", "Unsupported tracking speed")
        if "clean_action" in settings_in and settings_in["clean_action"] not in CLEAN_ACTIONS:
            return _fail("INVALID_CLEAN_ACTION", "Unsupported clean_action")
        for key in SETTINGS_BOOL_FIELDS:
            if key in settings_in and not isinstance(settings_in[key], bool):
                return _fail("INVALID_SETTINGS", "{} must be a boolean".format(key))
        for key in SETTINGS_INT_FIELDS:
            if key in settings_in and not _is_strict_int(settings_in[key]):
                return _fail("INVALID_SETTINGS", "{} must be an integer".format(key))
        for key in SETTINGS_FLOAT_FIELDS:
            if key in settings_in and not _is_finite_number(settings_in[key]):
                return _fail("INVALID_SETTINGS", "{} must be a finite number".format(key))

        if "distortion_model" in camera_in and camera_in["distortion_model"] not in DISTORTION_MODELS:
            return _fail("INVALID_DISTORTION_MODEL", "Unsupported distortion_model")
        if "units" in camera_in and camera_in["units"] not in CAMERA_UNITS:
            return _fail("INVALID_CAMERA_UNITS", "Unsupported camera units")
        for key in CAMERA_FLOAT_FIELDS:
            if key in camera_in and not _is_finite_number(camera_in[key]):
                return _fail("INVALID_CAMERA", "{} must be a finite number".format(key))
        pp_val = None
        if "principal_point" in camera_in:
            pp_val, pp_err = _validate_xy(camera_in["principal_point"], "principal_point")
            if pp_err is not None:
                return pp_err

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err

        trk_settings = clip.tracking.settings
        for key in ("default_motion_model", "default_pattern_match", "speed", "clean_action"):
            if key in settings_in:
                setattr(trk_settings, key, settings_in[key])
        for key in SETTINGS_BOOL_FIELDS:
            if key in settings_in and hasattr(trk_settings, key):
                setattr(trk_settings, key, settings_in[key])
        for key in SETTINGS_INT_FIELDS:
            if key in settings_in and hasattr(trk_settings, key):
                setattr(trk_settings, key, int(settings_in[key]))
        for key in SETTINGS_FLOAT_FIELDS:
            if key in settings_in and hasattr(trk_settings, key):
                setattr(trk_settings, key, float(settings_in[key]))

        cam = clip.tracking.camera
        for key in ("distortion_model", "units"):
            if key in camera_in:
                setattr(cam, key, camera_in[key])
        for key in CAMERA_FLOAT_FIELDS:
            if key in camera_in and hasattr(cam, key):
                setattr(cam, key, float(camera_in[key]))
        if pp_val is not None:
            cam.principal_point = pp_val

        return skill_success(
            "Updated tracking settings for '{}'".format(clip.name),
            clip_name=clip.name,
            settings=_settings_summary(trk_settings),
            camera=_camera_summary(cam),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to configure tracking settings")


def create_tracking_object(
    clip_name: str,
    name: str,
    scale: float = 1.0,
    keyframe_a: Optional[int] = None,
    keyframe_b: Optional[int] = None,
) -> Dict[str, Any]:
    """Create a named object tracking container on a movie clip."""
    try:
        if not isinstance(name, str) or not name.strip():
            return _fail("INVALID_NAME", "name must be a non-empty string")
        if not _is_finite_number(scale) or float(scale) <= 0.0:
            return _fail("INVALID_SCALE", "scale must be a positive finite number")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        for obj in clip.tracking.objects:
            if obj.name == name:
                return _fail("TRACKING_OBJECT_EXISTS", "Tracking object '{}' already exists".format(name))
        if keyframe_a is not None or keyframe_b is not None:
            clip_start, clip_end = _clip_frame_bounds(clip)
            ka = clip_start if keyframe_a is None else keyframe_a
            kb = clip_end if keyframe_b is None else keyframe_b
            validated, range_err = validate_frame_range(clip_start, clip_end, ka, kb)
            if range_err is not None:
                return range_err
            keyframe_a, keyframe_b = validated

        obj = clip.tracking.objects.new(name)
        obj.scale = float(scale)
        if keyframe_a is not None:
            obj.keyframe_a = _scene_to_clip_frame(clip, int(keyframe_a))
        if keyframe_b is not None:
            obj.keyframe_b = _scene_to_clip_frame(clip, int(keyframe_b))
        return skill_success(
            "Created tracking object '{}'".format(obj.name),
            clip_name=clip.name,
            tracking_object={
                "name": obj.name,
                "is_camera": bool(getattr(obj, "is_camera", False)),
                "scale": round(float(obj.scale), 6),
                "keyframe_a": _clip_to_scene_frame(clip, int(obj.keyframe_a)),
                "keyframe_b": _clip_to_scene_frame(clip, int(obj.keyframe_b)),
            },
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to create tracking object")


def set_solver_keyframes(
    clip_name: str,
    keyframe_a: int,
    keyframe_b: int,
    tracking_object: Optional[str] = None,
) -> Dict[str, Any]:
    """Set validated solver keyframes on a camera or object tracking target."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        clip_start, clip_end = _clip_frame_bounds(clip)
        validated, range_err = validate_frame_range(clip_start, clip_end, keyframe_a, keyframe_b)
        if range_err is not None:
            return range_err
        ka, kb = validated
        if ka == kb:
            return _fail("INVALID_FRAME_RANGE", "keyframe_a and keyframe_b must be distinct frames")
        obj.keyframe_a = _scene_to_clip_frame(clip, ka)
        obj.keyframe_b = _scene_to_clip_frame(clip, kb)
        return skill_success(
            "Set solver keyframes ({}, {}) on '{}:{}'".format(ka, kb, clip.name, obj.name),
            clip_name=clip.name,
            tracking_object=obj.name,
            keyframe_a=ka,
            keyframe_b=kb,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to set solver keyframes")


def detect_tracking_features(
    clip_name: str,
    frame: int,
    placement: str = "FRAME",
    margin: int = 16,
    threshold: float = 0.5,
    min_distance: int = 120,
    tracking_object: Optional[str] = None,
) -> Dict[str, Any]:
    """Detect candidate tracking features on an explicit validated frame."""
    try:
        if placement not in FEATURE_PLACEMENTS:
            return _fail("INVALID_PLACEMENT", "Unsupported placement: {}".format(placement))
        if not _is_strict_int(margin) or margin < 0:
            return _fail("INVALID_MARGIN", "margin must be a non-negative integer")
        if not _is_finite_number(threshold) or float(threshold) <= 0.0:
            return _fail("INVALID_THRESHOLD", "threshold must be a positive finite number")
        if not _is_strict_int(min_distance) or min_distance < 1:
            return _fail("INVALID_MIN_DISTANCE", "min_distance must be an integer >= 1")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        f, f_err = _validate_single_frame(clip, frame)
        if f_err is not None:
            return f_err

        before_count = len(obj.tracks)
        _set_active_tracking_object(clip, obj)
        scene = bpy.context.scene
        saved_scene_frame = int(scene.frame_current)
        try:
            scene.frame_set(f)
            with _clip_editor_context(bpy, clip, frame=f):
                op_result = bpy.ops.clip.detect_features(
                    placement=placement,
                    margin=int(margin),
                    threshold=float(threshold),
                    min_distance=int(min_distance),
                )
            if "FINISHED" not in op_result:
                return _fail(
                    "TRACKING_OPERATOR_FAILED",
                    "bpy.ops.clip.detect_features did not finish",
                    operator_result=sorted(str(r) for r in op_result),
                )
        finally:
            scene.frame_set(saved_scene_frame)
        after_count = len(obj.tracks)
        return skill_success(
            "Detected {} new feature(s) at frame {}".format(after_count - before_count, f),
            clip_name=clip.name,
            tracking_object=obj.name,
            frame=f,
            added_tracks=after_count - before_count,
            track_count=after_count,
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to detect tracking features")


def track_markers_bounded(
    clip_name: str,
    frame_start: int,
    frame_end: int,
    direction: str = "forward",
    track_names: Optional[Iterable[str]] = None,
    tracking_object: Optional[str] = None,
) -> Dict[str, Any]:
    """Track selected tracks step-by-step strictly within ``[frame_start, frame_end]``."""
    try:
        if direction not in TRACK_DIRECTIONS:
            return _fail("INVALID_DIRECTION", "direction must be 'forward' or 'backward'")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        clip_start, clip_end = _clip_frame_bounds(clip)
        validated, range_err = validate_frame_range(clip_start, clip_end, frame_start, frame_end)
        if range_err is not None:
            return range_err
        lo, hi = validated
        if lo == hi:
            return _fail("INVALID_FRAME_RANGE", "Tracking range must span at least 2 frames")

        requested_names = None
        if track_names is not None:
            if not isinstance(track_names, (list, tuple)) or not track_names:
                return _fail("INVALID_TRACK_NAMES", "track_names must be a non-empty list of track names")
            requested_names = set(track_names)
            missing = [n for n in requested_names if n not in obj.tracks]
            if missing:
                return _fail("TRACK_NOT_FOUND", "Unknown track(s): {}".format(", ".join(sorted(missing))))

        selected_tracks = [t for t in obj.tracks if requested_names is None or t.name in requested_names]
        if not selected_tracks:
            return _fail("NO_TRACKS", "No tracks available to track on '{}:{}'".format(clip.name, obj.name))

        saved_selection = {t.name: bool(t.select) for t in obj.tracks}
        preexisting_frames = {t.name: {int(m.frame) for m in t.markers} for t in selected_tracks}
        scene = bpy.context.scene
        saved_scene_start = int(scene.frame_start)
        saved_scene_end = int(scene.frame_end)
        saved_scene_frame = int(scene.frame_current)
        local_lo = _scene_to_clip_frame(clip, lo)
        local_hi = _scene_to_clip_frame(clip, hi)
        try:
            for t in obj.tracks:
                t.select = t in selected_tracks
            _set_active_tracking_object(clip, obj)
            backwards = direction == "backward"
            start_frame = hi if backwards else lo
            scene.frame_start = lo
            scene.frame_end = hi
            scene.frame_set(start_frame)
            with _clip_editor_context(bpy, clip, frame=start_frame):
                op_result = bpy.ops.clip.track_markers(backwards=backwards, sequence=True)
            if "FINISHED" not in op_result:
                return _fail(
                    "TRACKING_OPERATOR_FAILED",
                    "bpy.ops.clip.track_markers did not finish",
                    operator_result=sorted(str(r) for r in op_result),
                )
            # Remove muted sentinel markers Blender inserts just outside
            # [local_lo, local_hi] while leaving pre-existing markers untouched.
            for t in selected_tracks:
                prior = preexisting_frames[t.name]
                for marker in list(t.markers):
                    frame_num = int(marker.frame)
                    if (
                        (frame_num < local_lo or frame_num > local_hi)
                        and frame_num not in prior
                        and getattr(marker, "mute", False)
                    ):
                        t.markers.delete_frame(frame_num)
            steps_completed = hi - lo
        finally:
            scene.frame_start = saved_scene_start
            scene.frame_end = saved_scene_end
            scene.frame_set(saved_scene_frame)
            for t in obj.tracks:
                if t.name in saved_selection:
                    t.select = saved_selection[t.name]

        return skill_success(
            "Tracked {} track(s) {} across frames [{}, {}]".format(len(selected_tracks), direction, lo, hi),
            clip_name=clip.name,
            tracking_object=obj.name,
            direction=direction,
            frame_start=lo,
            frame_end=hi,
            steps_completed=steps_completed,
            tracked_names=[t.name for t in selected_tracks],
            tracks=[
                _track_to_dict(t, clip=clip, include_markers=False, frame_start=lo, frame_end=hi)
                for t in selected_tracks
            ],
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to track markers")


def solve_camera_motion(
    clip_name: str,
    tracking_object: Optional[str] = None,
    clear_existing: bool = False,
    setup_scene: bool = False,
) -> Dict[str, Any]:
    """Solve camera or object motion for a clip and return reconstruction metrics."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        pre_err = _validate_solve_preconditions(clip, obj)
        if pre_err is not None:
            return pre_err

        _set_active_tracking_object(clip, obj)
        with _clip_editor_context(bpy, clip):
            if clear_existing:
                bpy.ops.clip.clear_solution()
            result = bpy.ops.clip.solve_camera()
            if "FINISHED" not in result:
                return _fail(
                    "SOLVE_FAILED",
                    "bpy.ops.clip.solve_camera did not finish",
                    operator_result=sorted(str(r) for r in result),
                )
            if setup_scene and obj.reconstruction.is_valid:
                bpy.ops.clip.setup_tracking_scene()

        recon = _reconstruction_summary(obj.reconstruction)
        return skill_success(
            "Solved motion for '{}:{}' (valid={}, error={})".format(
                clip.name, obj.name, recon["is_valid"], recon["average_error"]
            ),
            clip_name=clip.name,
            tracking_object=obj.name,
            operator_result=sorted(str(r) for r in result),
            reconstruction=recon,
            camera=_camera_summary(clip.tracking.camera),
            counts=_clip_counts(clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to solve camera motion")


def clear_tracking_solution(
    clip_name: str,
    tracking_object: Optional[str] = None,
) -> Dict[str, Any]:
    """Clear solved reconstruction data for a camera or object tracking target."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        obj, obj_err = _tracking_object(clip, tracking_object)
        if obj_err is not None:
            return obj_err
        _set_active_tracking_object(clip, obj)
        with _clip_editor_context(bpy, clip):
            bpy.ops.clip.clear_solution()
        return skill_success(
            "Cleared tracking solution for '{}:{}'".format(clip.name, obj.name),
            clip_name=clip.name,
            tracking_object=obj.name,
            reconstruction=_reconstruction_summary(obj.reconstruction),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to clear tracking solution")


def configure_stabilization(
    clip_name: str,
    enabled: Optional[bool] = None,
    use_autoscale: Optional[bool] = None,
    use_stabilize_rotation: Optional[bool] = None,
    use_stabilize_scale: Optional[bool] = None,
    anchor_frame: Optional[int] = None,
    filter_type: Optional[str] = None,
    influence_location: Optional[float] = None,
    influence_rotation: Optional[float] = None,
    influence_scale: Optional[float] = None,
    scale_max: Optional[float] = None,
    location_tracks: Optional[Sequence[str]] = None,
    rotation_tracks: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Configure 2D stabilization settings and explicit location/rotation tracks."""
    try:
        if filter_type is not None and filter_type not in STABILIZATION_FILTERS:
            return _fail("INVALID_FILTER_TYPE", "Unsupported stabilization filter_type: {}".format(filter_type))
        for flag_name, flag_val in (
            ("enabled", enabled),
            ("use_autoscale", use_autoscale),
            ("use_stabilize_rotation", use_stabilize_rotation),
            ("use_stabilize_scale", use_stabilize_scale),
        ):
            if flag_val is not None and not isinstance(flag_val, bool):
                return _fail("INVALID_FLAG", "{} must be a boolean".format(flag_name))
        for num_name, num_val in (
            ("influence_location", influence_location),
            ("influence_rotation", influence_rotation),
            ("influence_scale", influence_scale),
        ):
            if num_val is not None and (not _is_finite_number(num_val) or float(num_val) < 0.0 or float(num_val) > 1.0):
                return _fail("INVALID_INFLUENCE", "{} must be a finite number in [0, 1]".format(num_name))
        if scale_max is not None and (not _is_finite_number(scale_max) or float(scale_max) < 1.0):
            return _fail("INVALID_SCALE_MAX", "scale_max must be a finite number >= 1.0")

        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        if anchor_frame is not None:
            _, f_err = _validate_single_frame(clip, anchor_frame)
            if f_err is not None:
                return f_err

        # Validate explicit track references before mutating stabilization lists.
        cam_obj, _ = _tracking_object(clip, None)
        if location_tracks is not None:
            missing_loc = [n for n in location_tracks if cam_obj is None or n not in cam_obj.tracks]
            if missing_loc:
                return _fail("TRACK_NOT_FOUND", "Unknown location track(s): {}".format(", ".join(missing_loc)))
        if rotation_tracks is not None:
            missing_rot = [n for n in rotation_tracks if cam_obj is None or n not in cam_obj.tracks]
            if missing_rot:
                return _fail("TRACK_NOT_FOUND", "Unknown rotation track(s): {}".format(", ".join(missing_rot)))

        stab = clip.tracking.stabilization
        if enabled is not None:
            stab.use_2d_stabilization = enabled
        if use_autoscale is not None:
            stab.use_autoscale = use_autoscale
        if use_stabilize_rotation is not None:
            stab.use_stabilize_rotation = use_stabilize_rotation
        if use_stabilize_scale is not None:
            stab.use_stabilize_scale = use_stabilize_scale
        if anchor_frame is not None:
            stab.anchor_frame = _scene_to_clip_frame(clip, int(anchor_frame))
        if filter_type is not None:
            stab.filter_type = filter_type
        if influence_location is not None:
            stab.influence_location = float(influence_location)
        if influence_rotation is not None:
            stab.influence_rotation = float(influence_rotation)
        if influence_scale is not None:
            stab.influence_scale = float(influence_scale)
        if scale_max is not None:
            stab.scale_max = float(scale_max)

        if (location_tracks is not None or rotation_tracks is not None) and cam_obj is not None:
            saved_selection = {t.name: bool(t.select) for t in cam_obj.tracks}
            try:
                _set_active_tracking_object(clip, cam_obj)
                with _clip_editor_context(bpy, clip):
                    if location_tracks is not None:
                        while len(stab.tracks) > 0:
                            stab.active_track_index = 0
                            bpy.ops.clip.stabilize_2d_remove()
                        wanted = set(location_tracks)
                        for t in cam_obj.tracks:
                            t.select = t.name in wanted
                        if wanted:
                            bpy.ops.clip.stabilize_2d_add()
                    if rotation_tracks is not None:
                        while len(stab.rotation_tracks) > 0:
                            stab.active_rotation_track_index = 0
                            bpy.ops.clip.stabilize_2d_rotation_remove()
                        wanted = set(rotation_tracks)
                        for t in cam_obj.tracks:
                            t.select = t.name in wanted
                        if wanted:
                            bpy.ops.clip.stabilize_2d_rotation_add()
            finally:
                for t in cam_obj.tracks:
                    if t.name in saved_selection:
                        t.select = saved_selection[t.name]

        return skill_success(
            "Updated 2D stabilization for '{}'".format(clip.name),
            clip_name=clip.name,
            stabilization=_stabilization_summary(stab, clip=clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to configure stabilization")


def get_stabilization_status(clip_name: str) -> Dict[str, Any]:
    """Read-only summary of a clip's 2D stabilization configuration."""
    try:
        import bpy

        clip, err = _clip_by_name(bpy, clip_name)
        if err is not None:
            return err
        return skill_success(
            "Read stabilization status for '{}'".format(clip.name),
            clip_name=clip.name,
            stabilization=_stabilization_summary(clip.tracking.stabilization, clip=clip),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect stabilization status")
