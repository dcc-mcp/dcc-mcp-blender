---
name: blender-grease-pencil
description: "Grease Pencil inspection, authoring, material/onion-skin configuration, and guarded conversion for legacy GPencil and Grease Pencil v3"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    domain: modeling
    layer: domain
    stage: authoring
    version: "1.0.0"
    tags: [blender, grease-pencil, gpencil, 2d-animation, stroke, layer, onion-skin, inspection]
    search-hint: "grease pencil, GPencil, grease_pencil_v3, drawing, stroke, layer, layer group, onion skin, mask, 2D animation, inspect"
    search-aliases: [grease pencil, GPencil, drawing, stroke, layer, onion skin, 2D animation]
    intent: "Inspect Blender Grease Pencil capabilities, objects, layers, groups, masks, onion-skin settings, frames, strokes, and bounded point/attribute summaries without hiding legacy GPencil versus Grease Pencil v3 data-model differences."
    recall-context:
      app_type: blender
      domain: modeling
      workflow_stage: authoring
      task_category: edit_authoring
    preconditions:
      - type: software
        name: blender
        version: ">=3.6"
    side-effects:
      modifies: true
      creates: true
      deletes: true
      targets: [grease_pencil_object, grease_pencil_layer, grease_pencil_frame, grease_pencil_stroke, material]
    produces: [grease_pencil_capabilities, grease_pencil_inventory, grease_pencil_inspection]
    requires: []
    tools: tools.yaml
---

# blender-grease-pencil

Read-only inspection and capability-reporting tools for Blender Grease Pencil
data. Supports both legacy GPencil (`GPENCIL` / `legacy_gpencil`) and Blender
4.3+/5.x Grease Pencil v3 (`GREASEPENCIL` / `grease_pencil_v3`) without hiding
data-model differences.

Every response includes an explicit `data_model` field
(`legacy_gpencil`, `grease_pencil_v3`, or `none`).

## Tools

| Tool | Description |
|---|---|
| `get_grease_pencil_capabilities` | Report Blender version, available data model, supported read fields, and exposed conversion operators |
| `list_grease_pencil_objects` | List Grease Pencil objects with explicit `data_model`, layer/material counts, and active layer/frame summary |
| `inspect_grease_pencil_object` | Inspect layers, layer groups (v3), onion-skin settings, masks, flags, frame numbers, stroke counts, and point counts |
| `inspect_grease_pencil_layer` | Inspect frames, strokes, and bounded point/attribute summaries for a named object and layer |
| `create_grease_pencil_object` | Create a Grease Pencil object and datablock using the host's native data model (`GREASEPENCIL` or `GPENCIL`) |
| `create_grease_pencil_layer` | Create a layer (with optional v3 `layer_group`; rejected explicitly on `legacy_gpencil`) |
| `create_grease_pencil_layer_group` | Create a v3 layer group; fails explicitly on `legacy_gpencil` |
| `update_grease_pencil_layer` | Update visibility, lock, opacity, blend mode, selection, ordering (`UP`/`DOWN`), onion-skin toggle, and masks |
| `manage_grease_pencil_frame` | Create, select, duplicate, or delete a frame (`delete` requires `confirm_delete=true`) |
| `add_grease_pencil_stroke` | Add a stroke with bounded points (1..1024) preserving model-specific field semantics |
| `edit_grease_pencil_stroke` | Update stroke attributes and bounded point entries |
| `duplicate_grease_pencil_stroke` | Duplicate an existing stroke on a frame |
| `delete_grease_pencil_stroke` | Delete a stroke (`confirm_delete=true` required) |
| `assign_grease_pencil_material` | Create or reuse a Grease Pencil material slot and optionally assign it to a stroke |
| `configure_grease_pencil_onion_skin` | Update onion-skin factor, mode, ranges, fade, loop, and custom colors |
| `convert_grease_pencil` | Convert to `MESH` or `CURVE` only via a `dir()`-verified host conversion operator |

## Data-model boundaries

- **Legacy GPencil (`legacy_gpencil`)**: object type `GPENCIL`, layer name from
  `info`, active frame from `active_frame`, strokes stored at `frame.strokes`,
  stroke cyclic flag `use_cyclic`, point coords/opacity as `co` / `strength`,
  no `layer_groups`, no `frame.drawing.attributes`.
- **Grease Pencil v3 (`grease_pencil_v3`)**: object type `GREASEPENCIL`, layer
  name from `name`, active frame from `current_frame()`, strokes stored at
  `frame.drawing.strokes`, stroke cyclic flag `cyclic`, point coords/opacity as
  `position` / `opacity`, plus `layer_groups` and `drawing.attributes`.
- Blender 5.x retains `bpy.ops.gpencil` for annotations only; capability checks
  and `convert_grease_pencil` inspect `dir(ops_namespace)` strictly so
  annotation-only lazy proxies never pass.
