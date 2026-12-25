---
name: blender-vse
description: "Typed Video Sequencer editing and audio workflows with explicit sequence editor and strip identifiers"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    layer: domain
    stage: authoring
    domain: render
    version: "1.0.0"
    tags: [blender, vse, sequencer, video, audio, strips, effects, mixdown]
    search-hint: "video sequencer, VSE, sequence editor, strip, movie, image, sound, audio, crossfade, effect, mixdown, export sequence"
    search-aliases: [video editing, timeline, audio editing, sound strip, movie strip, crossfade, color effect, speed effect, multicam, adjustment effect, render sequence, audio only export, missing media]
    intent: "Create and inspect typed VSE strips and effects, report missing media, and launch isolated sequence/audio exports."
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
      targets: [scene, file:video, file:audio]
    produces: [vse_timeline, media_dependencies, video_file, audio_file]
    requires: []
    tools: tools.yaml
---

# blender-vse

Use `blender-vse` for deterministic Video Sequencer assembly and audio
workflows. Scene-level tools take an explicit `scene_name`, and strip-level
tools take `scene_name` plus `strip_name`, and render job control tools use
`job_id`; active UI selection is never used as an implicit target.

## Typical sequence

1. `create_sequence_editor` ensures the named scene owns a sequence editor.
2. `create_vse_strips` creates typed movie, image, scene, movie clip, sound,
   meta, or effect strips. Each request is validated as a batch before any
   mutation: channel/frame overlap, duplicate names, and invalid media
   references fail with no partial edits.
3. `update_vse_strip` / `remove_vse_strip` adjust an explicit strip. Removal
   rejects strips still referenced by effects.
4. `get_sequence_editor` / `get_vse_timeline` return strips sorted by
   `(channel, frame_start, name)` plus a deterministic media dependency report
   with `missing_media` entries.
5. `set_vse_render_settings` configures the scene's render settings only.
   `start_vse_render_job` / `get_vse_render_job` / `cancel_vse_render_job`
   launch and observe a detached Blender worker writing into a fresh job
   directory; the live scene and its unsaved edits are never exported.

## Blender version differences

Blender 4.4+ exposes `sequence_editor.strips`; earlier versions use
`sequence_editor.sequences`. Effect creation adapts to the host's `new_effect`
signature (`frame_end` on Blender 4.x, `length` on Blender 5.x). Responses
report `strip_collection_api` and `blender_version`. Crossfade (`CROSS`,
`GAMMA_CROSS`), color, transform, speed, multicam, and adjustment effects are
mapped to native effect types; `SPEED` effects expose `speed_factor` and
`effect_fader` drives crossfade blending.

Audio-only output (`audio_only: true`) uses a detached Blender native mixdown
to an exact-length PCM WAV file in the job directory. Isolated jobs do not
assert waveform fidelity; independent media validation remains required.
