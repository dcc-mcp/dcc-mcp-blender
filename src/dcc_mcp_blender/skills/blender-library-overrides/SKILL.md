---
name: blender-library-overrides
description: "Inspect linked libraries and missing references, manage library overrides, make data local, and instantiate hierarchies with ownership readback"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    domain: scene
    layer: domain
    stage: scene
    version: "1.0.0"
    tags: [blender, library, linked-data, override, library-override, resync, make-local, instance]
    search-hint: "library override, linked library, missing library, indirect data, override create, resync override, reset override, clear override, make local, instantiate collection"
    search-aliases: [library overrides, linked datablocks, unresolved references, override editability, resync hierarchy, clear library override, make datablock local, collection instance, ownership readback]
    intent: "Inspect linked libraries and missing references, create/resync/reset/clear library overrides, convert linked data to local, and instantiate hierarchies with separate source-library and local-override identities."
    recall-context:
      app_type: blender
      domain: scene
      workflow_stage: scene
      task_category: mutate
    preconditions:
      - type: software
        name: blender
        version: ">=3.6"
    side-effects:
      creates: true
      modifies: true
      deletes: true
      file_output: false
      targets: [scene, collection, data_block, library]
    produces: [linked_library_report, library_override_state, instantiated_collection]
    requires: []
    tools: tools.yaml
---

# blender-library-overrides

Typed tools for Blender linked libraries, indirect data, missing references,
library override lifecycle management, and hierarchy instantiation with
ownership readback. Reuse `blender-scene-assembly` for basic view-layer
management, `merge_scene`, `append_from_blend`, and `link_from_blend`.

Every response separates `source_library` identity from `local_override`
identity so linked upstream assets and local overrides are never conflated.

## Tools

| Tool | Description |
|---|---|
| `inspect_linked_libraries` | Inspect linked libraries, indirect usage, nested parents, and missing references |
| `inspect_library_overrides` | Inspect override editability, resync status, properties, and unresolved references |
| `create_library_override` | Create a local library override for a linked data-block |
| `resync_library_override` | Resync a library override hierarchy with its source library |
| `reset_library_override` | Destructively reset overridden properties (requires `confirm_reset=true`) |
| `clear_library_override` | Destructively clear a library override (requires `confirm_clear=true`) |
| `make_datablock_local` | Destructively convert linked/override data to local (requires `confirm_make_local=true`) |
| `instantiate_linked_collection` | Instantiate a collection as a collection-instance Empty with ownership readback |
| `import_library_hierarchy` | Append or link data-blocks with ownership readback and optional override/scene link |

## Safety and version checks

- `reset_library_override` requires `confirm_reset=true`.
- `clear_library_override` requires `confirm_clear=true`.
- `make_datablock_local` requires `confirm_make_local=true`.
- `resync_library_override` with `enforce=true` requires `confirm_enforce=true`.
- Version-sensitive override and `make_local` signatures are inspected
  dynamically so calls stay compatible across Blender 3.6–5.x.
