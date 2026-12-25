"""Offline unit tests for motion tracking, jobs, and 2D masking contracts."""

from __future__ import annotations

import math
import sys
import types
from pathlib import Path

from dcc_mcp_blender import _mask_ops as mask_ops
from dcc_mcp_blender import _motion_tracking_jobs as mt_jobs
from dcc_mcp_blender import _motion_tracking_ops as mt_ops


class _FakeCollection(dict):
    def __init__(self, items=None, factory=None):
        super().__init__()
        self._factory = factory
        self.active = None
        for item in items or ():
            self[item.name] = item

    def __iter__(self):
        return iter(self.values())

    def new(self, *args, **kwargs):
        item = self._factory(*args, **kwargs)
        self[item.name] = item
        self.active = item
        return item

    def remove(self, item):
        self.pop(item.name, None)


class _FakeMarker:
    def __init__(self, frame, co=(0.0, 0.0), mute=False, is_keyed=False):
        self.frame = frame
        self.co = tuple(co)
        self.mute = mute
        self.is_keyed = is_keyed
        self.pattern_corners = ()
        self.search_min = (-0.1, -0.1)
        self.search_max = (0.1, 0.1)


class _FakeMarkers:
    def __init__(self):
        self._by_frame = {}

    def __iter__(self):
        return iter(self._by_frame.values())

    def __len__(self):
        return len(self._by_frame)

    def find_frame(self, frame, exact=False):
        return self._by_frame.get(int(frame))

    def insert_frame(self, frame, co=(0.0, 0.0)):
        marker = _FakeMarker(int(frame), co=co)
        self._by_frame[int(frame)] = marker
        return marker

    def delete_frame(self, frame):
        self._by_frame.pop(int(frame), None)


class _FakeTrack:
    def __init__(self, name="Track", frame=1):
        self.name = name
        self.motion_model = "Loc"
        self.pattern_match = "KEYFRAME"
        self.weight = 1.0
        self.average_error = 0.25
        self.hide = False
        self.lock = False
        self.select = False
        self.has_bundle = False
        self.bundle = (0.0, 0.0, 0.0)
        self.markers = _FakeMarkers()
        self.markers.insert_frame(frame, co=(0.0, 0.0))


class _FakeReconstruction:
    def __init__(self):
        self.is_valid = False
        self.average_error = 0.0
        self.cameras = []


class _FakeTrackingObject:
    def __init__(self, name="Camera", is_camera=True):
        self.name = name
        self.is_camera = is_camera
        self.scale = 1.0
        self.keyframe_a = 1
        self.keyframe_b = 5
        self.tracks = _FakeCollection(factory=_FakeTrack)
        self.plane_tracks = []
        self.reconstruction = _FakeReconstruction()


class _FakeSettings:
    def __init__(self):
        self.default_motion_model = "Loc"
        self.default_pattern_match = "KEYFRAME"
        self.speed = "FASTEST"
        self.clean_action = "SELECT"
        self.default_pattern_size = 21
        self.default_search_size = 71
        self.default_margin = 0
        self.default_frames_limit = 0
        self.clean_frames = 0
        self.default_correlation_min = 0.75
        self.default_weight = 1.0
        self.distance = 1.0
        self.object_distance = 1.0
        self.clean_error = 0.0
        self.use_default_red_channel = True
        self.use_default_green_channel = True
        self.use_default_blue_channel = True
        self.use_default_brute = False
        self.use_default_mask = False
        self.use_default_normalization = False
        self.use_keyframe_selection = False
        self.use_tripod_solver = False
        self.refine_intrinsics_focal_length = False
        self.refine_intrinsics_principal_point = False
        self.refine_intrinsics_radial_distortion = False
        self.refine_intrinsics_tangential_distortion = False


class _FakeCamera:
    def __init__(self):
        self.distortion_model = "POLYNOMIAL"
        self.units = "MILLIMETERS"
        self.focal_length = 24.0
        self.focal_length_pixels = 1000.0
        self.sensor_width = 35.0
        self.pixel_aspect = 1.0
        self.principal_point = (0.0, 0.0)
        for field in mt_ops.CAMERA_FLOAT_FIELDS:
            if not hasattr(self, field):
                setattr(self, field, 0.0)


class _FakeStabilization:
    def __init__(self):
        self.use_2d_stabilization = False
        self.use_autoscale = False
        self.use_stabilize_rotation = False
        self.use_stabilize_scale = False
        self.anchor_frame = 1
        self.filter_type = "BILINEAR"
        self.influence_location = 1.0
        self.influence_rotation = 1.0
        self.influence_scale = 1.0
        self.scale_max = 2.0
        self.target_position = (0.0, 0.0)
        self.target_rotation = 0.0
        self.target_scale = 1.0
        self.tracks = []
        self.rotation_tracks = []
        self.active_track_index = 0
        self.active_rotation_track_index = 0


class _FakeTracking:
    def __init__(self):
        self.objects = _FakeCollection([_FakeTrackingObject("Camera", is_camera=True)], factory=_FakeTrackingObject)
        self.active_object_index = 0
        self.settings = _FakeSettings()
        self.camera = _FakeCamera()
        self.stabilization = _FakeStabilization()
        self.reconstruction = self.objects["Camera"].reconstruction


class _FakeClip:
    def __init__(self, name="Clip", filepath="", source="SEQUENCE", frame_start=1, frame_duration=10):
        self.name = name
        self.filepath = filepath
        self.source = source
        self.size = (128, 72)
        self.frame_start = frame_start
        self.frame_duration = frame_duration
        self.frame_offset = 0
        self.fps = 24.0
        self.is_missing = False
        self.tracking = _FakeTracking()


class _FakeParent:
    def __init__(self):
        self.id_type = "MOVIECLIP"
        self.id = None
        self.parent = ""
        self.sub_parent = ""
        self.type = "POINT_TRACK"


class _FakeMaskPoint:
    def __init__(self):
        self.co = (0.0, 0.0)
        self.handle_type = "AUTO"
        self.handle_left = (0.0, 0.0)
        self.handle_right = (0.0, 0.0)
        self.handle_left_type = "AUTO"
        self.handle_right_type = "AUTO"
        self.weight = 1.0
        self.feather_points = []
        self.parent = _FakeParent()
        self.select_control_point = False


class _FakePoints(list):
    def add(self, count):
        for _ in range(count):
            self.append(_FakeMaskPoint())


class _FakeSpline:
    def __init__(self):
        self.use_cyclic = False
        self.use_fill = True
        self.use_self_intersection_check = False
        self.offset_mode = "EVEN"
        self.weight_interpolation = "LINEAR"
        self.points = _FakePoints([_FakeMaskPoint()])


class _FakeMaskLayer:
    def __init__(self, name="Layer"):
        self.name = name
        self.alpha = 1.0
        self.blend = "MERGE_ADD"
        self.falloff = "SMOOTH"
        self.fill_solver = "SWEEP_LINE"
        self.invert = False
        self.hide = False
        self.hide_render = False
        self.hide_select = False
        self.use_fill_holes = False
        self.use_fill_overlap = False
        self.select = False
        self.splines = _FakeSplines()
        self.keyframes = []

    def keyframe_insert(self, data_path, frame):
        self.keyframes.append((data_path, frame))


class _FakeSplines(list):
    def __init__(self):
        super().__init__()
        self.active = None

    def new(self):
        spline = _FakeSpline()
        self.append(spline)
        self.active = spline
        return spline


class _FakeMask:
    def __init__(self, name="Mask"):
        self.name = name
        self.frame_start = 1
        self.frame_end = 100
        self.active_layer_index = 0
        self.layers = _FakeCollection(factory=_FakeMaskLayer)
        self.animation_data = None


def _install_fake_bpy(monkeypatch, clips=None, masks=None):
    fake = types.ModuleType("bpy")
    fake.app = types.SimpleNamespace(version=(5, 2, 3), binary_path="")
    fake.data = types.SimpleNamespace(
        filepath="",
        movieclips=_FakeCollection(clips, factory=lambda name: _FakeClip(name=name)),
        masks=_FakeCollection(masks, factory=lambda name: _FakeMask(name=name)),
    )
    fake.context = types.SimpleNamespace(
        window=None,
        scene=types.SimpleNamespace(frame_set=lambda f: None),
    )
    fake.ops = types.SimpleNamespace()
    monkeypatch.setitem(sys.modules, "bpy", fake)
    return fake


def test_detect_missing_sequence_frames(tmp_path):
    for idx in (1, 2, 4, 5):
        (tmp_path / "shot_{:04d}.png".format(idx)).write_bytes(b"png")
    first = str(tmp_path / "shot_0001.png")
    report = mt_ops.detect_missing_sequence_frames(first, frame_start=101, frame_duration=5, source_type="SEQUENCE")
    assert report["source_exists"] is True
    assert report["missing_frames"] == [103]
    assert report["missing_frame_count"] == 1
    assert report["checked_frames"] == 5


def test_validate_frame_range_rejects_out_of_bounds_and_inverted():
    ok, err = mt_ops.validate_frame_range(1, 10, 2, 8)
    assert ok == (2, 8) and err is None
    _, err = mt_ops.validate_frame_range(1, 10, 8, 2)
    assert err["context"]["code"] == "INVALID_FRAME_RANGE"
    _, err = mt_ops.validate_frame_range(1, 10, 0, 5)
    assert err["context"]["code"] == "FRAME_OUT_OF_RANGE"
    _, err = mt_ops.validate_frame_range(1, 10, True, 5)
    assert err["context"]["code"] == "INVALID_FRAME_RANGE"


def test_marker_crud_mute_and_delete(monkeypatch, tmp_path):
    frame1 = tmp_path / "f_0001.png"
    frame1.write_bytes(b"png")
    clip = _FakeClip(name="ShotA", filepath=str(frame1), frame_start=1, frame_duration=5)
    _install_fake_bpy(monkeypatch, clips=[clip])

    res = mt_ops.add_tracking_track("ShotA", "T1", 1, [0.25, 0.5], motion_model="Affine")
    assert res["success"] is True
    assert res["context"]["counts"]["marker_count"] == 1

    # Out-of-range marker is rejected without mutating track
    bad = mt_ops.set_tracking_marker("ShotA", "T1", 9, co=[0.5, 0.5])
    assert bad["success"] is False and bad["context"]["code"] == "FRAME_OUT_OF_RANGE"

    res = mt_ops.set_tracking_marker("ShotA", "T1", 3, co=[0.4, 0.5])
    assert res["success"] is True and res["context"]["created"] is True
    assert res["context"]["counts"]["marker_count"] == 2

    muted = mt_ops.mute_tracking_markers("ShotA", "T1", mute=True, frame_start=2, frame_end=5)
    assert muted["success"] is True and muted["context"]["updated_count"] == 1
    assert muted["context"]["counts"]["muted_marker_count"] == 1

    diag = mt_ops.inspect_movie_clip("ShotA", include_tracks=True, include_markers=True)
    assert diag["success"] is True
    assert diag["context"]["clip"]["missing_frames"] == [2, 3, 4, 5]
    assert diag["context"]["clip"]["counts"]["marker_count"] == 2
    assert diag["context"]["clip"]["reconstruction"]["is_valid"] is False

    deleted = mt_ops.delete_tracking_marker("ShotA", "T1", frame=3)
    assert deleted["success"] is True and deleted["context"]["counts"]["marker_count"] == 1

    deleted_track = mt_ops.delete_tracking_marker("ShotA", "T1", delete_track=True)
    assert deleted_track["success"] is True and deleted_track["context"]["counts"]["track_count"] == 0


def test_tracking_settings_and_solve_guards(monkeypatch):
    clip = _FakeClip(name="ShotB", frame_start=1, frame_duration=10)
    _install_fake_bpy(monkeypatch, clips=[clip])

    bad = mt_ops.configure_tracking_settings("ShotB", settings={"default_motion_model": "INVALID"})
    assert bad["success"] is False and bad["context"]["code"] == "INVALID_MOTION_MODEL"

    bad_cam = mt_ops.configure_tracking_settings("ShotB", camera={"focal_length": math.nan})
    assert bad_cam["success"] is False and bad_cam["context"]["code"] == "INVALID_CAMERA"

    ok = mt_ops.configure_tracking_settings(
        "ShotB",
        settings={"default_motion_model": "LocRot", "default_correlation_min": 0.85, "use_tripod_solver": False},
        camera={"distortion_model": "BROWN", "focal_length": 35.0, "brown_k1": -0.02},
    )
    assert ok["success"] is True
    assert ok["context"]["settings"]["default_motion_model"] == "LocRot"
    assert ok["context"]["camera"]["focal_length"] == 35.0
    assert ok["context"]["camera"]["distortion_model"] == "BROWN"

    solve_err = mt_ops.solve_camera_motion("ShotB")
    assert solve_err["success"] is False and solve_err["context"]["code"] == "INSUFFICIENT_TRACKS"

    kf_err = mt_ops.set_solver_keyframes("ShotB", 4, 4)
    assert kf_err["success"] is False and kf_err["context"]["code"] == "INVALID_FRAME_RANGE"

    stab_err = mt_ops.configure_stabilization("ShotB", location_tracks=["MissingTrack"])
    assert stab_err["success"] is False and stab_err["context"]["code"] == "TRACK_NOT_FOUND"


def test_tracking_job_validation(monkeypatch):
    clip = _FakeClip(name="ShotC", frame_start=1, frame_duration=10)
    _install_fake_bpy(monkeypatch, clips=[clip])

    assert mt_jobs.start_tracking_job("invalid", "ShotC")["context"]["code"] == "INVALID_JOB_TYPE"
    assert mt_jobs.start_tracking_job("track", "ShotC")["context"]["code"] == "INVALID_FRAME_RANGE"
    assert (
        mt_jobs.start_tracking_job("track", "ShotC", frame_start=1, frame_end=20)["context"]["code"]
        == "FRAME_OUT_OF_RANGE"
    )
    assert mt_jobs.start_tracking_job("solve", "ShotC")["context"]["code"] == "INSUFFICIENT_TRACKS"
    assert mt_jobs.get_tracking_job("nonexistent")["context"]["code"] == "JOB_NOT_FOUND"
    assert mt_jobs.cancel_tracking_job("nonexistent")["context"]["code"] == "JOB_NOT_FOUND"
    missing_blend = mt_jobs.start_tracking_job(
        "track", "ShotC", frame_start=1, frame_end=5, blend_filepath=str(Path("nope.blend"))
    )
    assert missing_blend["context"]["code"] == "BLEND_NOT_FOUND"


def test_mask_crud_spline_parent_and_keyframe(monkeypatch):
    clip = _FakeClip(name="Plate", frame_start=1, frame_duration=10)
    clip.tracking.objects["Camera"].tracks.new("Anchor", 1)
    _install_fake_bpy(monkeypatch, clips=[clip])

    created = mask_ops.create_mask("Roto", frame_start=1, frame_end=10)
    assert created["success"] is True
    assert mask_ops.create_mask("Roto")["context"]["code"] == "MASK_EXISTS"

    layer = mask_ops.create_mask_layer("Roto", "Hero", alpha=0.8, blend="ADD", falloff="LINEAR")
    assert layer["success"] is True

    spline = mask_ops.create_mask_spline(
        "Roto",
        "Hero",
        points=[
            {"co": [0.2, 0.2], "handle_type": "ALIGNED", "weight": 0.5},
            {"co": [0.8, 0.2]},
            {"co": [0.5, 0.8]},
        ],
        use_cyclic=True,
    )
    assert spline["success"] is True and spline["context"]["spline"]["point_count"] == 3

    bad_pt = mask_ops.update_mask_spline_point("Roto", "Hero", 0, 9, co=[0.1, 0.1])
    assert bad_pt["success"] is False and bad_pt["context"]["code"] == "POINT_NOT_FOUND"

    pt = mask_ops.update_mask_spline_point("Roto", "Hero", 0, 0, weight=0.25)
    assert pt["success"] is True and pt["context"]["point"]["weight"] == 0.25

    parented = mask_ops.set_mask_parent("Roto", "Hero", 0, clip_name="Plate", track_name="Anchor")
    assert parented["success"] is True and parented["context"]["updated_points"] == 3

    kf = mask_ops.keyframe_mask("Roto", frame=5, layer_name="Hero", alpha=0.4)
    assert kf["success"] is True and kf["context"]["inserted_alpha"] is True

    inspected = mask_ops.inspect_mask("Roto")
    assert inspected["success"] is True
    assert inspected["context"]["mask"]["point_count"] == 3
    assert inspected["context"]["mask"]["layers"][0]["splines"][0]["parented_point_count"] == 3

    cleared = mask_ops.set_mask_parent("Roto", "Hero", 0, point_index=0, clear=True)
    assert cleared["success"] is True and cleared["context"]["cleared"] is True

    assert mask_ops.remove_mask_layer("Roto", "Hero")["success"] is True
    assert mask_ops.remove_mask("Roto")["success"] is True
