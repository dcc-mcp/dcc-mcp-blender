---
name: blender-sculpt-paint
description: >-
  Blender sculpting and painting skill for sculpt mode setup, symmetry, masks,
  face sets, visibility, bounded stroke job specification, multiresolution,
  voxel/remesh, dynamic-topology detail settings, vertex/weight/texture paint
  setup, and bounded paint data edits. Use before falling back to blender-scripting.
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    domain: lookdev
    layer: domain
    stage: authoring
    version: "1.0.0"
    tags: [blender, sculpt, painting, multires, remesh, vertex-paint, weight-paint, texture-paint]
    search-hint: >-
      sculpt mode, sculpt brush, symmetry, sculpt mask, face sets, sculpt visibility,
      sculpt stroke, multiresolution, multires add subdivide remove, voxel remesh,
      remesh modifier, dynamic topology, sculpt detail, vertex paint, weight paint,
      texture paint, paint brush, color attribute, vertex weights, paint mask
    search-aliases: [sculpting, sculpting workspace, painting, sculpt mask, vertex colors, skin weights, texture painting, multires subdivide, voxel remesh, dyntopo]
    intent: "Set up and edit Blender sculpt and paint data through typed, version-aware tools with explicit object and mode preconditions."
    recall-context:
      app_type: blender
      domain: lookdev
      workflow_stage: authoring
      task_category: mutate
    preconditions:
      - type: software
        name: blender
        version: ">=4.0"
      - type: scene_state
        predicate: has_open_scene
    side-effects:
      modifies: true
      creates: true
      deletes: true
      targets: [mesh_data, sculpt_mask, face_set, color_attribute, vertex_group, image_texture]
    produces: [sculpt_state, multires_state, paint_state, capability_report]
    requires: []
    tools: tools.yaml
---

# blender-sculpt-paint

Typed sculpting and painting tools for Blender meshes. Every tool verifies the
target object exists, is a `MESH`, and is in the required mode before running a
context-sensitive operator. Setup/configuration tools are kept separate from
long-running stroke or bake jobs; data API edits are preferred wherever possible.

## Capability checks

Call `get_sculpt_paint_capabilities` first when targeting multiple Blender
versions. It reports the exact live `tool_settings.sculpt` property names and
available operators. Legacy toggles such as `use_dyntopo` or `use_paint_mask`
are reported as unavailable on builds where they were removed rather than being
silently ignored. `get_sculpt_settings` and `get_paint_state` return the active
mode, target object, and resolved readback values.

## Tool groups

| Group | Tools |
|---|---|
| Capabilities | `get_sculpt_paint_capabilities`, `list_sculpt_brushes` |
| Sculpt setup | `enter_sculpt_mode`, `exit_sculpt_mode`, `get_sculpt_settings`, `set_sculpt_settings`, `set_sculpt_detail` |
| Sculpt data | `set_sculpt_mask`, `set_sculpt_face_sets`, `set_sculpt_visibility`, `apply_sculpt_stroke` |
| Multiresolution | `add_multires`, `configure_multires`, `get_multires`, `subdivide_multires`, `remove_multires` |
| Remeshing | `voxel_remesh`, `mesh_remesh` |
| Paint setup | `enter_paint_mode`, `set_paint_brush`, `set_paint_mask`, `get_paint_state` |
| Paint data | `set_vertex_color`, `set_vertex_weight`, `set_texture_paint_color` |

## Workflow boundaries

- Enter `SCULPT` mode with `enter_sculpt_mode` before setting symmetry, masks,
  face sets, visibility, or detail. Return to `OBJECT` mode for multires and
  remesh operations.
- `apply_sculpt_stroke` validates and describes a bounded stroke job; it does
  not execute interactive viewport gestures, and rejects background sessions
  with an explicit precondition error. Use `set_sculpt_mask` and
  `set_sculpt_face_sets` for deterministic headless edits.
- `subdivide_multires` performs one modifier subdivision step and is separate
  from long higher-level bakes. `voxel_remesh` and `mesh_remesh` are explicit
  destructive topology operations.
- Enter `VERTEX_PAINT`, `WEIGHT_PAINT`, or `TEXTURE_PAINT` with
  `enter_paint_mode`, then use `set_paint_brush` for setup and the bounded data
  tools for color, weight, or single-pixel edits. `set_vertex_color` requires an
  existing color attribute; `enter_paint_mode` can create a default `Col`
  attribute on request.
