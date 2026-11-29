# Fixed-seed surface scatter

Build a Geometry Nodes modifier that scatters points over a mesh surface. The
modifier outputs one loose mesh vertex per point, so the result can be measured
directly or used as input to a later operation. The source mesh stays editable.

## Build the graph

Use a task-owned mesh with faces and a new, local node group. For a repeatable
fixture, use `blender-data-geometry.create_mesh_from_data` with the name
`ScatterSurface`, vertices `[[-4, -4, 0], [4, -4, 0], [4, 4, 0], [-4, 4, 0]]`
and faces `[[0, 1, 2, 3]]`.

1. Run `create_geometry_node_group` with `name="Seeded Scatter"` and
   `template="pass_through"`.
2. Run `inspect_geometry_node_interface`. Add two `INPUT` sockets with
   `create_geometry_node_socket`: `Density` of type `NodeSocketFloat` and
   `Seed` of type `NodeSocketInt`. Pass the current interface revision for each
   edit and keep the returned socket identifiers.
3. Use `blender-shader-nodes.create_node` with
   `node_tree_ref={"kind":"geometry","group_name":"Seeded Scatter"}`. Create
   `Distribute` (`GeometryNodeDistributePointsOnFaces`, default Random mode)
   and `Points to Vertices` (`GeometryNodePointsToVertices`).
4. Use `blender-shader-nodes.connect_nodes` with the same tree reference and
   these endpoints. The final connection replaces the template's single input
   link on Group Output.

   | From node | From socket | To node | To socket |
   | --- | --- | --- | --- |
   | Group Input | Geometry | Distribute | Mesh |
   | Group Input | Density | Distribute | Density |
   | Group Input | Seed | Distribute | Seed |
   | Distribute | Points | Points to Vertices | Points |
   | Points to Vertices | Mesh | Group Output | Geometry |

5. Use `assign_geometry_node_group` to assign the group to `ScatterSurface`
   with `modifier_name="Scatter"`. Use `set_geometry_node_modifier_input`
   with the socket identifiers as `input_name` and JSON values `2.0` for
   density and `37` for seed. Set density explicitly on every modifier using
   this group.

## Verify and save

1. Read `evaluate_geometry_nodes_info`. Match the two input identifiers and
   their values. Use the Blender dependency graph to observe the evaluated
   object's mesh separately. The native E2E reads its vertex positions after
   updating the view layer and releases the temporary mesh after inspection.
2. Check that the evaluated output has loose vertices on the source surface.
   At density `2.0`, change the seed to `71`, confirm the positions change,
   then restore `37` and compare the sorted positions with the baseline.
3. Keep seed `37` and raise density to `12.0`. Check that the output for the
   fixture contains more vertices. Confirm that the source still has its four
   original vertices and one quad.
4. Save with `blender-scene.save_scene` to a new `.blend` and reopen it with
   `blender-scene.open_scene`. Read back the modifier inputs and compare the
   evaluated positions with the pre-save result. Compare each run against
   itself on the same Blender build and source mesh.
