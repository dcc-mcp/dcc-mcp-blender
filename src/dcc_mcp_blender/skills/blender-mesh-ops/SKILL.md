---
name: blender-mesh-ops
description: >-
  Blender authoring skill for verified modeling verbs, polygon inspection,
  cleanup, topology mutation, hard-surface edge intent, UV generation,
  material assignment, hierarchy, and modifiers. Use for mesh modeling or
  editing before falling back to blender-scripting.
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    layer: domain
    stage: authoring
    domain: modeling
    version: "1.0.0"
    tags: [blender, mesh, polygon, topology, modeling]
    search-hint: >-
      mesh topology, polygon count, cleanup mesh, triangulate, combine meshes,
      create primitive, loft sections, lathe profile, extrude faces, bevel edges,
      inset faces, boolean, edge loop, array instances, mirror, pivot, freeze transforms,
      auto UV, UV projection, assign material, select by material
      inspect mesh components, vertex coordinates, edge adjacency, face normals,
      mark sharp edge, UV seam, subdivision crease, bevel weight
    search-aliases: [polygon edit, hard surface modeling, fuselage loft, revolve profile, rotor array, pivot origin, mesh cleanup, topology fix, UV projection, material binding]
    intent: "Build and verify polygon models through the shared cross-DCC modeling vocabulary."
    recall-context:
      app_type: blender
      domain: modeling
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
      targets: [mesh_data, polygon, vertex]
    produces: [mesh_data, polygon_count, topology_report]
    requires: []
    tools: tools.yaml
    groups: groups.yaml
    recipes: references/RECIPES.yaml
---

# blender-mesh-ops

Typed polygon modeling and mesh editing tools for Blender. The lightweight
`mesh-edit` group remains active by default. The larger `modeling` group is
inactive until requested and covers the shared DCC verbs for primitive,
loft/lathe, hard-surface edits, modifiers, pivots, hierarchy, cleanup, UVs, and
material assignment. Mutating modeling tools read Blender state back before
reporting success.

Prefer `blender-objects` for object transforms and selection, `blender-mesh` for
modifier management, `blender-uv-ops` for UVs, and `blender-scripting` only
after checking this typed surface.

### Solid pointed arches

`create_pointed_arch` creates a closed, all-quad U-shaped solid for deep door
and window surrounds. Load the `modeling` group first. `width` is the clear
opening, `spring_height` is the jamb height, `rise` is the pointed head rise,
`frame_width` is horizontal jamb / vertical crown thickness, and `depth` is
physical reveal depth. Curved head thickness is not a constant normal offset.
The opening bottom center is the origin; X spans width, Z height, and the
solid occupies Y=0 through Y=depth. Use object transforms to orient it on a
side wall. The tool leaves selection and active object unchanged, rejects
existing names, and does not cut the wall behind the opening, create glass,
assign material, bevel, or unwrap UVs. Follow with the corresponding typed
tools. Recess the glazing and cut the wall separately so the depth remains
visible; a coplanar opaque wall can hide the entire reveal.

## Component discovery

Use `inspect_mesh_components` before choosing vertex, edge, or face indices.
It reads the original mesh in Object mode without changing selection or mode.
Coordinates, centroids, and normal filters are object-local, not evaluated or
world-space. The optional bounds filter tests each component's centroid.

Pages contain at most 256 records. Pass `next_offset` and the returned
`revision` as `expected_revision` for subsequent pages, with unchanged filters.
The token covers mesh identity, coordinates, normals and connectivity; changes
to these reject stale paging. It is process-local, not a durable ID or an
evaluated/world-space geometry revision. Discard indices after edits or reloads.

For `extrude_faces`, `bevel_edges`, `inset`, and `add_edge_loop`, pass the same
token as `expected_revision`. The tool checks it on the host main thread
before changing mode, selection, or geometry. Stale, malformed, unreadable,
oversized, and non-Object-mode meshes fail without an edit. Query again and
choose fresh indices; never retry the old indices with the guard removed.
Omitting the optional token on those four topology tools preserves legacy
unguarded behavior. `set_mesh_edge_intent` always requires the token.

Use the sequence `inspect_mesh_components -> guarded edit -> inspect_mesh_components`.
Read the edit's topology evidence before querying the resulting mesh. The
guard prevents a stale target; it is not rollback or cancellation once the
native operator starts. UVs, materials, selection, transforms, and modifiers
are outside this original-mesh revision contract.

The scan rejects meshes above 100,000 total vertices/edges/faces/loops.
Connectivity lists are capped at 64 entries per relation, with full counts and
`connectivity_complete=false` when truncated. A rejected scan never returns
a partial revision. For example, query faces with `normal_direction=[0,0,1]`
and `normal_min_dot=0.9` to find locally upward-facing faces.

## Hard-surface edge intent

1. Discover edges with `inspect_mesh_components(component="edge")`. Select
   indices by endpoints and adjacency, then use `inspect_mesh_edge_intent` to
   read those edges' sharp flags, UV seams, subdivision creases and bevel
   weights. Pass the original-mesh revision when reusing selected indices.
2. Load the `modeling` group and call `set_mesh_edge_intent` with the current
   revision, 1–256 unique edge indices, and an `intent` object such as
   `{"sharp": true, "seam": true, "crease": 0.5, "bevel_weight": 0.75}`.
   The patch applies to every listed edge of a local, single-user mesh in
   Object mode. Supply only the fields to patch. Set `false` or `0` to clear
   a value. Missing layers read as implicit defaults.
3. Verify the returned records. After an error with an unverified rollback,
   inspect the mesh before retrying. The revision guards edge identity and mesh
   geometry. Read current intent before deciding which values to patch.

Save a `.blend` to retain the four native edge attributes. For OBJ delivery,
export with UVs, normals and materials enabled, then import into a clean scene
and inspect the geometry, per-corner UVs and normals, and face materials.
On smoothly shaded adjacent faces, compare the corner normals on both sides
of a sharp edge. OBJ reads back the resulting shading and UV coordinates.
Use the `.blend` to recover the editable sharp and seam flags, creases and
bevel weights.

## Modeling recipes

The sibling `references/RECIPES.yaml` publishes structured Blender modeling
plans through Core's `recipes__list`, `recipes__get`, `recipes__search`,
`recipes__validate`, and `recipes__apply` tools. Every step routes strictly to
a concrete tool published in `tools.yaml` with inputs aligned to that tool's
schema. Core returns the plan verbatim without substituting `${param}`
placeholders or applying defaults, so callers materialize each placeholder
from the validated inputs (falling back to the schema `default`) before
dispatching the step and checking the tool receipt (`result["context"]`)
against `output_contract`.

For UV recipes (`auto_uv` and `uv_project`), Blender's native readback uses
`active_uv_map`, `uv_map_count`, `uv_coordinate_count`, and `uv_digest`
(mapping `active_uv_map` to canonical `uv_set` and `uv_coordinate_count` to
canonical `uv_count`). Optional arguments without a static default in
`tools.yaml` (such as `expected_revision` for guarded topology edits) remain
direct tool calls rather than recipe placeholders.
