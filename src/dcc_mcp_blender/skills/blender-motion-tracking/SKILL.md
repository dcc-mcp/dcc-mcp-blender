---
name: blender-motion-tracking
description: "Typed Movie Clip Editor workflows for clip loading, marker tracking, camera/object solving, stabilization, and background jobs"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    domain: render
    layer: domain
    stage: authoring
    version: "1.0.0"
    tags: [blender, motion-tracking, movie-clip, vfx, camera-solve, stabilization, markers]
    search-hint: "movie clip editor, motion tracking, camera solve, object tracking, tracking markers, stabilize footage, missing frames, track forward, track backward, reconstruction error"
    search-aliases: [vfx tracking, matchmove, camera tracking, 2d stabilization, solve error, feature detection, tracking job, tracking settings, lens distortion]
    intent: "Load and inspect movie clips, manage tracking markers, run bounded tracking or solving jobs with progress/cancellation, and configure 2D stabilization."
    recall-context:
      app_type: blender
      domain: render
      workflow_stage: authoring
      task_category: mutate
    preconditions:
      - type: software
        name: blender
        version: ">=3.0"
      - type: scene_state
        predicate: has_open_scene
    side-effects:
      file_output: true
      targets: [scene, file:blend]
    produces: [movie_clip, tracking_markers, camera_solve, stabilization_settings]
    requires: []
    tools: tools.yaml
---

# blender-motion-tracking

Use `blender-motion-tracking` for explicit Movie Clip Editor tracking, camera
and object solving, 2D stabilization, and read-only footage diagnostics.
Every tool targets explicit `clip_name`, `tracking_object`, `track_name`, or
`job_id` identifiers instead of relying on active UI selection.

## Typical workflow

1. **Load and diagnose footage**: `load_movie_clip` loads an explicit movie or
   image sequence path and detects missing frames. `list_movie_clips`,
   `inspect_movie_clip`, `list_tracking_tracks`, and `get_stabilization_status`
   are read-only diagnostics that work without starting a solve.
2. **Author markers and settings**: `add_tracking_track`,
   `set_tracking_marker`, `mute_tracking_markers`, `delete_tracking_marker`,
   `detect_tracking_features`, `configure_tracking_settings`,
   `create_tracking_object`, and `set_solver_keyframes` validate frame ranges
   and enums before calling Blender.
3. **Track and solve**:
   - Use `track_markers_bounded` for short synchronous frame-by-frame tracking
     strictly within `[frame_start, frame_end]` (forward or backward).
   - Use `solve_camera_motion` for synchronous solving after verifying track
     counts and distinct solver keyframes; use `clear_tracking_solution` to reset.
   - Use `start_tracking_job` / `get_tracking_job` / `cancel_tracking_job` for
     long-running tracking or solving passes. Jobs run in a detached Blender
     worker (from `blend_filepath` or a `copy=True` snapshot of the current
     scene), report `progress` and `current_frame`, persist `result.json`, and
     support reliable process-level cancellation.
4. **Stabilize footage**: `configure_stabilization` updates 2D stabilization
   flags, anchor frame, filter type, influence weights, and explicit location or
   rotation tracks by name.
