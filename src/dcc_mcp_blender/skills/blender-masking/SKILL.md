---
name: blender-masking
description: "Typed 2D mask authoring for layers, splines, points, feathering, track parenting, and animation"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    domain: render
    layer: domain
    stage: authoring
    version: "1.0.0"
    tags: [blender, masking, rotoscope, spline, feather, movie-clip, vfx, animation]
    search-hint: "2d mask, rotoscope, mask layer, mask spline, spline point, feather weight, mask parent, track parent, mask shape key"
    search-aliases: [roto, mask animation, feather contour, clip mask, garbage matte, spline handle, mask parenting]
    intent: "Create, edit, inspect, feather, parent to tracking markers, and animate 2D masks with explicit identifiers."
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
      file_output: false
      targets: [scene]
    produces: [mask_datablock, mask_summary]
    requires: []
    tools: tools.yaml
---

# blender-masking

Use `blender-masking` for explicit 2D mask authoring, rotoscoping, feather
control, tracking-marker parenting, and mask animation. All operations address
explicit `mask_name`, `layer_name`, `spline_index`, and `point_index` targets
rather than active UI selection.

## Typical workflow

1. **Create and inspect**: `create_mask`, `list_masks`, `inspect_mask`, and
   `remove_mask` manage mask datablocks and return layer/spline/point/animation
   summaries.
2. **Layers and splines**: `create_mask_layer`, `update_mask_layer`,
   `remove_mask_layer`, `create_mask_spline`, and `update_mask_spline_point`
   configure blend modes, falloff, fill solvers, coordinates, and handles.
3. **Feathering and parenting**: `set_mask_feather` updates feather weights,
   adds feather contour vertices (requires an initialized `IMAGE_EDITOR`
   `view2d`; returns `FEATHER_VIEW_UNAVAILABLE` in headless mode on the default
   screen), or clears feather weights via a scoped `IMAGE_EDITOR` context.
   `set_mask_parent` binds a point or whole spline to a movie clip
   `POINT_TRACK` or `PLANE_TRACK` (or clears parenting).
4. **Animation**: `keyframe_mask` inserts layer `alpha` keyframes and/or mask
   spline shape keyframes (`bpy.ops.mask.shape_key_insert`) at an explicit
   frame, targeting all splines in the layer or an explicit `spline_index`.
