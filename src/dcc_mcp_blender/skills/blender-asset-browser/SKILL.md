---
name: blender-asset-browser
description: "Configure and inspect Blender Asset Browser libraries, catalogs, asset marks, metadata, tags, and previews"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    domain: pipeline
    layer: domain
    stage: pipeline
    version: "1.0.0"
    tags: [blender, asset-browser, asset-library, catalog, asset-mark, metadata, tags, preview]
    search-hint: "asset browser, asset library, catalog, blender_assets.cats.txt, mark asset, clear asset, asset metadata, asset tags, asset preview"
    search-aliases: [asset browser, asset catalog, asset library preferences, mark datablock asset, unmark asset, asset tags, asset description, asset preview, catalog uuid]
    intent: "Configure Blender Asset Browser libraries and catalogs, mark or clear asset data-blocks, and edit or inspect asset metadata with separate source-library and local-override identities."
    recall-context:
      app_type: blender
      domain: pipeline
      workflow_stage: pipeline
      task_category: mutate
    preconditions:
      - type: software
        name: blender
        version: ">=3.6"
    side-effects:
      creates: true
      modifies: true
      deletes: false
      file_output: true
      targets: [preferences, filesystem, data_block]
    produces: [asset_libraries, asset_catalogs, asset_metadata]
    requires: []
    tools: tools.yaml
---

# blender-asset-browser

Typed tools for Blender's Asset Browser data systems beyond filesystem
discovery (use `blender-asset-source` for filesystem scanning and
`blender-library-overrides` for linked libraries and overrides).

Every response touching a data-block keeps `source_library` identity and
`local_override` identity strictly separate.

## Tools

| Tool | Description |
|---|---|
| `list_asset_libraries` | List configured Asset Browser libraries and catalog status |
| `configure_asset_library` | Create or update a named Asset Browser library in preferences |
| `list_asset_catalogs` | Parse `blender_assets.cats.txt` read-only without mutating disk |
| `upsert_asset_catalog` | Atomically create or update a catalog entry in `blender_assets.cats.txt` |
| `mark_datablock_asset` | Mark a local data-block as an asset with optional metadata and preview |
| `update_datablock_asset_metadata` | Edit description, author, copyright, license, catalog, tags, or preview |
| `clear_datablock_asset` | Destructively clear an asset mark (requires `confirm_clear=true`) |
| `inspect_datablock_asset` | Inspect one data-block's asset metadata and preview state |
| `list_marked_assets` | List marked assets across data-block types with optional filters |

## Safety and version checks

- `clear_datablock_asset` fails closed unless `confirm_clear` is literal `true`.
- Pure linked data-blocks cannot be marked, edited, or cleared directly.
- Responses include `blender_version` and `api_capabilities` for version-aware
  fields (`import_method` in 3.5+, `use_relative_path` in 4.0+, `copyright` and
  `license` in 3.6+, `catalog_id` in 3.1+).
