---
name: blender-validation
description: "Blender modeling-state, scene, mesh, material, animation, asset-build, photographic-shot, and export readiness validation"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    layer: domain
    stage: validation
    domain: pipeline
    version: "1.0.0"
    tags: [blender, modeling, model-state, model-quality, reference-fit, fixed-view, validation, pipeline, scene-checks, asset-build, snapshot, photographic-shot, export-readiness]
    search-hint: "export model state, model-state, model quality, reference fit, fixed-view evidence, camera alignment, modeling acceptance, validate asset build, build contract, compare snapshot, validate scene, validate mesh, material validation, animation validation, photographic shot, export readiness, severity report"
    search-aliases: [modeling state, reference driven modeling, reference fit, build validation, contract validation, rebuild check, snapshot compare, scene check, mesh check, validation report, pre-export check, diagnostic, issue scan, sanity check, quality check, lint scene]
    intent: "Run structured modeling-state, reference-fit, fixed-view, asset build, and scene validation checks before export or publish."
    recall-context:
      app_type: blender
      domain: pipeline
      workflow_stage: validation
      task_category: query
    preconditions:
      - type: software
        name: blender
        version: ">=4.0"
      - type: scene_state
        predicate: has_open_scene
    side-effects:
      modifies: false
      creates: false
      targets: [validation_report]
    produces: [validation_report, issue_list]
    requires: []
    tools: tools.yaml
---

# blender-validation

Typed validation checks for Blender assets before export or publish.

Validation tools return structured reports with stable issue codes and
`info`/`warning`/`error` severities. Use these checks before interchange/export
tools or local publish preparation so agents can reason over machine-readable
failure causes instead of scraping arbitrary script output.

`export_model_state` is the modeling entry point for cross-DCC acceptance. Use
it after a modeling mutation and before export or publish. It returns the
versioned `dcc-mcp/model-state@1` shape and marks partial or unavailable host
evidence explicitly so a later spec check can report `unknown`.

`evaluate_reference_fit` combines the versioned `dcc-mcp/model-state@1`
readback with `dcc-mcp/model-spec@1` checks, bounded reference alignment, and
fixed-view evidence. Omit `target` or `integrity` from a capture only when the
evidence is genuinely unavailable: each missing field yields `unknown` rather
than a false `pass`, while invalid values yield `fail`. When building captures
for `target="active_viewport"`, pair the reviewed view's PNG path with the
`context.integrity` object returned by `inspect_image_integrity`:

```json
{"view": "front", "width": 1920, "height": 1080, "target": "active_viewport",
 "camera_name": "DCC_MCP_ReviewCamera", "integrity": {"status": "ok", "bytes": 12345}}
```

It returns `pass`, `fail`, or `unknown` while keeping
failed checks and missing evidence observable; it never blocks or rolls back
a modeling mutation. Use `align_reference_view` to place one bounded
orthographic camera for the front, side, top, or three-quarter review view
(create the camera through `blender-camera` first). Activate that camera as
`scene.camera` and switch to camera view before capturing the viewport through
`blender-render.capture_viewport`, inspect PNG completeness with
`inspect_image_integrity`, and pass the capture metadata (including `camera_name`
and `view`) to `evaluate_fixed_view_evidence` or
`evaluate_reference_fit.captures`. `capture_viewport` reports only the file
path, dimensions, and capture method; PNG integrity alone does not prove the
capture came from the intended camera or view, so record the active camera and
review view as part of the capture metadata.

`validate_photographic_shot` checks the complete real-toy contract before a
render. Supply the hero, eye-focus target, background, floor, wall, and
motivated source references. The active scene camera remains the default when
`camera_name` is omitted. The report covers metric scene scale, Poly Haven PBR
maps with object-space box projection on the hero, supplied toy parts,
background, floor, and wall, life-size environment dimensions, physical camera
limits, continuous camera animation and endpoint extensions, bevels on every
supplied toy part, animated `hide_render`, the selected Cycles profile with an
OptiX or Metal backend, motivated lighting, required preview color safety for
final shots, and the photographic compositor finish. FINAL validation also
checks the preview evidence sidecar produced by
`render_photographic_test_still`.

`validate_asset_build_manifest` checks declared scene parts, armature controls,
actions, reference approvals, output files, and optional snapshot drift. Use
`compare_asset_snapshot` when a rebuild should be checked against a saved scene
state without storing raw mesh data. Set `strict_snapshot` when snapshot drift
must fail the delivery gate.

Use `validate_scene_bounds` for reference-driven modeling and delivery checks
that depend on a selected world-space projection. Select objects by exact names
or name prefixes, exclude presentation helpers by prefix, and compare the
resulting width-to-height ratio with an explicit tolerance. The tool reports
the measured bounds and the stable issue codes `SCENE_BOUNDS_EMPTY`,
`SCENE_BOUNDS_DEGENERATE`, and `SCENE_BOUNDS_RATIO_MISMATCH` without changing
the scene.
