---
name: blender-portable-scene
description: Save a new self-contained native scene copy with relative render output and file-browser path metadata audited for publication. Use only for an explicitly authorized task-owned scene.
license: MIT
metadata:
  dcc-mcp:
    dcc: blender
    layer: domain
    stage: interchange
    domain: interchange
    version: "1.0.0"
    recall-context:
      app_type: blender
      domain: interchange
      workflow_stage: interchange
      task_category: file_output
    side-effects:
      creates: false
      modifies: false
      deletes: false
      file_output: true
      targets: [file:blend, path_metadata]
    tools: tools.yaml
    tags: [blender, publish, native, paths, portable]
    search-hint: publish portable self-contained native blend copy private path metadata
    search-aliases: [portable blend, relative path, public native copy, privacy audit, self-contained blend, bpy.ops.wm.save_as_mainfile]
    intent: "Save a new bounded self-contained native scene copy with relative paths audited for publication; never overwrites."
---

# Self-contained scene copy

This bounded tool takes a caller-declared output root, supplied alongside `filepath` by the same caller, and never overwrites an existing file. The server enforces containment against this caller-supplied root but does not pin an independent trusted root, so the containment check is a path-traversal invariant, not a trusted authorization boundary. Output paths reject symlinks and reparse points. It temporarily clears file-browser directory metadata, makes render output Blender-relative, and saves an uncompressed copy into a staging directory. A conservative path-string scan must pass before atomic no-clobber file publication. The active scene's render and browser settings are restored. It rejects external libraries, texts, clips, sounds, volumes/caches, movie or sequence images, unpacked file images, non-built-in fonts, nonempty or unrecognized sequence editors, complex modifiers, object drivers, and script or IES nodes in material/world/light trees and node groups. Empty sequence editors are allowed because they contain no strips or media dependencies. It is not an arbitrary-scene sanitizer or a general secret detector. Asset licences and intentional public metadata still require review. Reopen the delivered copy through native tools, compare geometry/material/animation state and render it before calling the source package accepted.
