---
name: blender-typed-data
description: >-
  Typed Blender curve (Bezier, NURBS, poly), text, metaball, and OpenVDB volume
  creation, inspection, property editing, splines/elements, and safe conversion.
  Use this instead of raw Python for non-mesh geometry data families.
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    domain: modeling
    layer: domain
    stage: authoring
    version: "1.0.0"
    tags: [blender, curve, bezier, nurbs, poly, spline, text, font, metaball, volume, vdb, convert]
    search-hint: >-
      curve, bezier, nurbs, poly spline, bevel, taper, convert curve to mesh,
      text, font, alignment, extrude, metaball, metaball elements, volume,
      OpenVDB, VDB filepath, grid discovery, relink volume
    search-aliases: [curve, spline, bezier curve, nurbs curve, poly curve, bevel curve, taper curve, convert to mesh, text, font, text object, metaball, meta ball, volume, VDB, OpenVDB, relink volume, convert]
    intent: "Create, inspect, edit, and convert typed Blender curve, text, metaball, and volume objects with explicit object and data-block contracts."
    recall-context:
      app_type: blender
      domain: modeling
      workflow_stage: authoring
      task_category: mutate
    preconditions:
      - type: software
        name: blender
        version: ">=3.6"
      - type: scene_state
        predicate: has_open_scene
    side-effects:
      modifies: true
      creates: true
      targets: [curve, spline, text, font, metaball, volume, mesh]
    produces: [curve_inspection, text_inspection, metaball_inspection, volume_inspection, object_summary, converted_mesh]
    requires: []
    tools: tools.yaml
---

# Typed curve, text, metaball, and volume skills

These tools cover the Blender data families outside ordinary meshes. Every
readback includes the object summary (type, name, linked/library ownership,
data-block name and user count, collections, transform, and materials) plus
the typed data-block summary. Selection, active object, frame, and mode are
preserved. Creation tools never overwrite existing objects or orphan data-blocks
with the same name.

## Curves

`create_curve` creates `BEZIER`, `NURBS`, or `POLY` splines from explicit
control-point objects. Bezier points accept optional `handle_left` /
`handle_right` coordinates and `AUTO`, `VECTOR`, `ALIGNED`, or `FREE` handle
types; default handles are `AUTO`. NURBS points accept a positive `weight`,
`spline.order_u` (2–4), and `spline.endpoint_u`; `radius_interpolation` is
supported on NURBS splines when the host exposes it. 2D curves require local
Z=0 controls. Spline indices in `edit_curve_splines` are positional and the
spline list is atomically replaced with validated rollback.

`set_curve_properties` edits bounded `dimensions`, `fill_mode`, `resolution_u`,
`extrude`, `bevel_depth`, `bevel_resolution`, `bevel_mode`, `twist_mode`,
`bevel_object`, `taper_object`, and optional `use_fill_caps` / `use_map_taper`.
Properties absent on older Blender versions are reported in
`unsupported_properties` without failing the supported edits. Bevel and taper
objects must be existing Blender `CURVE` objects; radius modulation along the
curve is available through `use_map_taper` when the host supports it.

## Text

`create_text_data` and `set_text_properties` cover `body`, `size`, `align_x`,
`align_y`, `extrude`, `bevel_depth`, `bevel_resolution`, character/word/line
spacing, `offset`, `shear`, and an existing named `font_name`. Built-in and
loaded fonts are read back with their name, filepath, and library ownership.

## Metaballs

`create_metaball` and `edit_metaball_elements` accept `BALL`, `CAPSULE`,
`PLANE`, `ELLIPSOID`, and `CUBE` elements with bounded coordinates, radius,
stiffness, axis sizes, rotation, and `use_negative`.
`set_metaball_properties` edits `resolution`, `render_resolution`, `threshold`,
and `update_method` where available.

## Volumes

`create_volume`, `set_volume_properties`, and `relink_volume` manage OpenVDB
volume data-blocks: filepath, sequence settings, viewport display density and
slice/wireframe controls, and render step size/precision/space/clipping. Grid
names and data types are read back through native `grids` discovery when an
OpenVDB file is loaded. `relink_volume` restores the previous filepath if the
new path triggers a grid load error. No VDB file is created or modified.

## Conversion

`convert_typed_data` converts `CURVE`/`FONT`/`META` objects to `MESH`. It wraps the native
conversion operator, verifies the resulting mesh data-block and object type,
and restores the original selection and active object. For metaballs, Blender
replaces the source object during conversion, so do not retain Python
references to the original object afterwards.
