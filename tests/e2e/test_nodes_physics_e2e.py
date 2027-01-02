"""E2E tests for shader nodes, geometry nodes, and physics skills."""

from __future__ import annotations

import pytest

bpy = pytest.importorskip("bpy", reason="bpy not available - run inside Blender Python interpreter")

pytestmark = pytest.mark.e2e

from tests.e2e.conftest import load_skill  # noqa: E402


def _new_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _new_scene_without_fluid():
    """Reset the scene and drop any fluid modifier before resetting again.

    Removing fluid modifiers first keeps one unstable test from taking down
    the whole interpreter, which would otherwise hide every result collected
    after it.
    """
    for obj in list(bpy.data.objects):
        for modifier in list(getattr(obj, "modifiers", [])):
            if getattr(modifier, "type", None) == "FLUID":
                obj.modifiers.remove(modifier)
    bpy.ops.wm.read_factory_settings(use_empty=True)


class TestShaderNodesE2E:
    def setup_method(self):
        _new_scene()

    def test_list_and_update_principled_inputs(self):
        mat = bpy.data.materials.new("E2EShader")
        mat.use_nodes = True

        list_mod = load_skill("blender-shader-nodes", "list_material_nodes")
        list_result = list_mod.list_material_nodes(material_name="E2EShader")
        assert list_result["success"] is True
        assert list_result["context"]["count"] >= 1

        set_mod = load_skill("blender-shader-nodes", "set_principled_input")
        result = set_mod.set_principled_input(
            material_name="E2EShader",
            input_name="Metallic",
            value=0.75,
        )
        assert result["success"] is True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        assert bsdf.inputs["Metallic"].default_value == pytest.approx(0.75)


class TestGeometryNodesE2E:
    def setup_method(self):
        _new_scene()

    def test_add_and_list_geometry_nodes_modifier(self):
        bpy.ops.mesh.primitive_cube_add()
        cube_name = bpy.context.active_object.name

        add_mod = load_skill("blender-geometry-nodes", "add_geometry_nodes_modifier")
        result = add_mod.add_geometry_nodes_modifier(
            object_name=cube_name,
            name="E2E Geometry Nodes",
            group_name="E2E Geometry Group",
        )
        assert result["success"] is True

        list_mod = load_skill("blender-geometry-nodes", "list_geometry_nodes_modifiers")
        list_result = list_mod.list_geometry_nodes_modifiers(object_name=cube_name)
        assert list_result["success"] is True
        assert list_result["context"]["count"] == 1


class TestPhysicsE2E:
    def setup_method(self):
        _new_scene()

    def test_add_update_and_remove_rigid_body(self):
        bpy.ops.mesh.primitive_cube_add()
        cube_name = bpy.context.active_object.name
        cube = bpy.data.objects[cube_name]

        add_mod = load_skill("blender-physics", "add_rigid_body")
        add_result = add_mod.add_rigid_body(object_name=cube_name, mass=2.0, collision_shape="BOX")
        assert add_result["success"] is True
        assert cube.rigid_body is not None

        set_mod = load_skill("blender-physics", "set_rigid_body_properties")
        set_result = set_mod.set_rigid_body_properties(object_name=cube_name, mass=3.0, friction=0.1)
        assert set_result["success"] is True
        assert cube.rigid_body.mass == pytest.approx(3.0)

        remove_mod = load_skill("blender-physics", "remove_rigid_body")
        remove_result = remove_mod.remove_rigid_body(object_name=cube_name)
        assert remove_result["success"] is True

    def test_cloth_collision_status_and_dry_run_cache(self):
        bpy.ops.mesh.primitive_plane_add(size=2.0)
        cloth_name = bpy.context.active_object.name
        cloth_obj = bpy.data.objects[cloth_name]

        add_cloth_mod = load_skill("blender-physics", "add_cloth_modifier")
        cloth_result = add_cloth_mod.add_cloth_modifier(
            object_name=cloth_name,
            name="E2E Cloth",
            settings={"quality": 3, "mass": 0.25},
        )
        assert cloth_result["success"] is True
        assert cloth_obj.modifiers["E2E Cloth"].type == "CLOTH"

        bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0, 0, -1.0))
        collision_name = bpy.context.active_object.name
        collision_obj = bpy.data.objects[collision_name]

        add_collision_mod = load_skill("blender-physics", "add_collision_modifier")
        collision_result = add_collision_mod.add_collision_modifier(
            object_name=collision_name,
            settings={"thickness_outer": 0.08},
        )
        assert collision_result["success"] is True
        assert collision_obj.modifiers["Collision"].type == "COLLISION"

        list_mod = load_skill("blender-physics", "list_simulation_modifiers")
        list_result = list_mod.list_simulation_modifiers()
        assert list_result["success"] is True
        assert list_result["context"]["count"] >= 2

        status_mod = load_skill("blender-physics", "get_simulation_status")
        status_result = status_mod.get_simulation_status(object_name=cloth_name)
        assert status_result["success"] is True
        assert status_result["context"]["modifier_count"] == 1

        bake_mod = load_skill("blender-physics", "bake_simulation")
        bake_result = bake_mod.bake_simulation(
            object_name=cloth_name,
            modifier_name="E2E Cloth",
            frame_start=1,
            frame_end=2,
            dry_run=True,
        )
        assert bake_result["success"] is True
        assert bake_result["context"]["dry_run"] is True

        clear_mod = load_skill("blender-physics", "clear_simulation_cache")
        clear_result = clear_mod.clear_simulation_cache(
            object_name=cloth_name,
            modifier_name="E2E Cloth",
            dry_run=True,
        )
        assert clear_result["success"] is True
        assert clear_result["context"]["dry_run"] is True


class TestFluidE2E:
    """Real-Blender assertions for the Mantaflow fluid paths.

    The unit suite can only mock these, so the property names that
    set_fluid_settings and the fluid_type aliases advertise are pinned here
    against Blender's own RNA. If a name ever moves, this fails on every
    supported Blender version in CI rather than in production.
    """

    def setup_method(self):
        # Fluid modifiers are removed before the reset: see
        # _new_scene_without_fluid for why.
        _new_scene_without_fluid()

    def teardown_method(self):
        _new_scene_without_fluid()

    def _cube(self, name="E2E Fluid Cube"):
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.active_object
        obj.name = name
        return obj

    def test_add_domain_and_set_domain_settings(self):
        """Set a domain option and read it back.

        Existence is not the assertion: resolution_divisions passed every
        has-property check run against a mock and did nothing on real Blender.
        Only a round trip catches that.
        """
        obj = self._cube()

        add_mod = load_skill("blender-physics", "add_fluid_modifier")
        add_result = add_mod.add_fluid_modifier(object_name=obj.name, fluid_type="DOMAIN", name="E2E Domain")
        assert add_result["success"] is True, add_result.get("error")

        modifier = obj.modifiers["E2E Domain"]
        assert modifier.type == "FLUID"
        assert modifier.fluid_type == "DOMAIN"
        # Domain options live on a nested block, not on the modifier itself.
        domain = modifier.domain_settings
        assert domain is not None

        set_mod = load_skill("blender-physics", "set_fluid_settings")
        result = set_mod.set_fluid_settings(
            object_name=obj.name,
            modifier_name="E2E Domain",
            domain_settings={"resolution_max": 48},
        )
        assert result["success"] is True, result.get("error")
        assert result["context"]["domain_applied"] == {"resolution_max": 48}, result["context"]
        assert result["context"]["skipped"] == []
        assert domain.resolution_max == 48

    def test_domain_settings_round_trip_on_a_domain_modifier(self):
        """Domain knobs go in domain_settings and come back changed.

        time_scale lives on the domain block, not on the modifier, so it has to
        be sent through domain_settings; sent via settings it is skipped, and
        the tool now rejects that route instead of reporting success.
        """
        obj = self._cube()
        add_mod = load_skill("blender-physics", "add_fluid_modifier")
        add_mod.add_fluid_modifier(object_name=obj.name, fluid_type="DOMAIN", name="E2E Domain")

        modifier = obj.modifiers["E2E Domain"]
        assert modifier.domain_settings is not None
        before = modifier.domain_settings.time_scale

        set_mod = load_skill("blender-physics", "set_fluid_settings")
        result = set_mod.set_fluid_settings(
            object_name=obj.name,
            modifier_name="E2E Domain",
            domain_settings={"time_scale": before + 0.5},
        )
        assert result["success"] is True, result.get("error")
        assert result["context"]["domain_applied"] == {"time_scale": pytest.approx(before + 0.5)}
        assert result["context"]["not_applied"] == []
        assert modifier.domain_settings.time_scale == pytest.approx(before + 0.5)

    def test_domain_only_settings_via_settings_are_rejected(self):
        """A domain knob sent to settings must fail, not silently skip."""
        obj = self._cube()
        add_mod = load_skill("blender-physics", "add_fluid_modifier")
        add_mod.add_fluid_modifier(object_name=obj.name, fluid_type="DOMAIN", name="E2E Domain")

        modifier = obj.modifiers["E2E Domain"]
        before = modifier.domain_settings.time_scale

        set_mod = load_skill("blender-physics", "set_fluid_settings")
        result = set_mod.set_fluid_settings(
            object_name=obj.name,
            modifier_name="E2E Domain",
            settings={"time_scale": before + 0.5},
        )
        assert result["success"] is False
        assert "domain block" in result["message"].lower()
        assert "time_scale" in result["error"]
        assert modifier.domain_settings.time_scale == before, "rejected call must not write"

    def test_fluid_settings_reject_half_applied_batches(self):
        """A rejected domain_settings must leave modifier settings untouched."""
        obj = self._cube()
        add_mod = load_skill("blender-physics", "add_fluid_modifier")
        add_mod.add_fluid_modifier(object_name=obj.name, fluid_type="FLOW", name="E2E Flow")

        set_mod = load_skill("blender-physics", "set_fluid_settings")
        result = set_mod.set_fluid_settings(
            object_name=obj.name,
            modifier_name="E2E Flow",
            domain_settings={"resolution_max": 64},
        )
        # FLOW has no domain block, so the call must fail before writing.
        assert result["success"] is False
        assert "nothing was changed" in result["error"].lower()

    def test_fluid_type_enum_matches_the_documented_values(self):
        """Every value the tool offers must be assignable to fluid_type.

        Blender allows one FLUID modifier per object, so each value needs its
        own object.
        """
        add_mod = load_skill("blender-physics", "add_fluid_modifier")

        for index, fluid_type in enumerate(("DOMAIN", "FLOW", "EFFECTOR")):
            obj = self._cube(f"E2E Fluid {index}")
            name = f"E2E {fluid_type}"
            result = add_mod.add_fluid_modifier(object_name=obj.name, fluid_type=fluid_type, name=name)
            assert result["success"] is True, f"{fluid_type}: {result.get('error')}"
            assert obj.modifiers[name].fluid_type == fluid_type

    def test_second_fluid_modifier_is_reported_not_crashed(self):
        """A second FLUID modifier must fail cleanly, not raise AttributeError."""
        obj = self._cube()
        add_mod = load_skill("blender-physics", "add_fluid_modifier")

        first = add_mod.add_fluid_modifier(object_name=obj.name, fluid_type="FLOW", name="E2E Flow")
        assert first["success"] is True, first.get("error")

        second = add_mod.add_fluid_modifier(object_name=obj.name, fluid_type="EFFECTOR", name="E2E Second")
        assert second["success"] is False
        assert "already has a fluid modifier" in second["message"].lower()
        assert "E2E Flow" in second["error"]
        assert len(obj.modifiers) == 1, "the rejected call must not add a modifier"

    def test_legacy_fluid_types_are_rejected_without_orphans(self):
        obj = self._cube()
        add_mod = load_skill("blender-physics", "add_fluid_modifier")

        for legacy, needle in (
            ("OBSTACLE", "modifier.effector_settings.effector_type = 'COLLISION'"),
            ("INFLOW", "modifier.flow_settings.flow_behavior = 'INFLOW'"),
            ("OUTFLOW", "modifier.flow_settings.flow_behavior = 'OUTFLOW'"),
        ):
            result = add_mod.add_fluid_modifier(object_name=obj.name, fluid_type=legacy, name=f"E2E {legacy}")
            assert result["success"] is False, legacy
            assert needle in result["error"], result["error"]

        assert len(obj.modifiers) == 0, "a rejected fluid type must not create a modifier"

    def test_flow_settings_properties_advertised_by_the_error_exist(self):
        """Pin the property paths the alias errors tell callers to set."""
        add_mod = load_skill("blender-physics", "add_fluid_modifier")

        flow_obj = self._cube("E2E Flow Cube")
        flow = add_mod.add_fluid_modifier(object_name=flow_obj.name, fluid_type="FLOW", name="E2E Flow")
        assert flow["success"] is True, flow.get("error")
        flow_settings = flow_obj.modifiers["E2E Flow"].flow_settings
        assert flow_settings is not None, "FLOW modifier must expose flow_settings"
        # Advertised as modifier.flow_settings.flow_behavior / .flow_type.
        assert hasattr(flow_settings, "flow_behavior")
        assert hasattr(flow_settings, "flow_type")

        effector_obj = self._cube("E2E Effector Cube")
        effector = add_mod.add_fluid_modifier(object_name=effector_obj.name, fluid_type="EFFECTOR", name="E2E Effector")
        assert effector["success"] is True, effector.get("error")
        effector_settings = effector_obj.modifiers["E2E Effector"].effector_settings
        assert effector_settings is not None, "EFFECTOR modifier must expose effector_settings"
        # Advertised as modifier.effector_settings.effector_type.
        assert hasattr(effector_settings, "effector_type")

    def test_dynamic_paint_canvas_and_surface(self):
        obj = self._cube("E2E Paint Canvas")

        add_mod = load_skill("blender-physics", "add_dynamic_paint_modifier")
        result = add_mod.add_dynamic_paint_modifier(object_name=obj.name, paint_type="CANVAS", name="E2E Canvas")
        assert result["success"] is True, result.get("error")

        modifier = obj.modifiers["E2E Canvas"]
        assert modifier.type == "DYNAMIC_PAINT"
        assert modifier.ui_type == "CANVAS"

        surface_mod = load_skill("blender-physics", "add_dynamic_paint_surface")
        surface_result = surface_mod.add_dynamic_paint_surface(
            object_name=obj.name,
            modifier_name="E2E Canvas",
            surface_type="PAINT",
            name="E2E Surface",
        )
        if not surface_result["success"]:
            # canvas_surfaces.new() is not exposed by every build; the tool has
            # to say so explicitly rather than failing with a traceback.
            assert "canvas_surfaces.new()" in surface_result["error"]
            assert "surface_slot_add" in surface_result["error"]
            return

        assert surface_result["context"]["surface"]["surface_type"] == "PAINT"

        list_mod = load_skill("blender-physics", "list_dynamic_paint_surfaces")
        list_result = list_mod.list_dynamic_paint_surfaces(object_name=obj.name)
        assert list_result["success"] is True
        assert list_result["context"]["count"] >= 1


class TestParticleAuthoringE2E:
    def setup_method(self):
        _new_scene()

    def _cube_with_particles(self, name="E2E Particles"):
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.active_object
        obj.name = name
        add_mod = load_skill("blender-physics", "add_particle_system")
        result = add_mod.add_particle_system(object_name=name, name="E2E System")
        assert result["success"] is True, result.get("error")
        return obj

    def test_hair_mode_children_and_instance(self):
        obj = self._cube_with_particles()
        psettings = obj.modifiers["E2E System"].particle_system.settings

        hair_mod = load_skill("blender-physics", "set_particle_hair")
        hair_result = hair_mod.set_particle_hair(
            object_name=obj.name,
            system_name="E2E System",
            enabled=True,
            settings={"hair_length": 2.5},
        )
        assert hair_result["success"] is True, hair_result.get("error")
        assert psettings.type == "HAIR"
        assert psettings.hair_length == pytest.approx(2.5)
        assert hair_result["context"]["skipped"] == []

        children_mod = load_skill("blender-physics", "set_particle_children")
        children_result = children_mod.set_particle_children(
            object_name=obj.name,
            system_name="E2E System",
            child_type="INTERPOLATED",
            rendered_child_count=40,
        )
        assert children_result["success"] is True, children_result.get("error")
        # rendered_child_count is the rendered amount and exists on every
        # supported version; child_nbr is the display amount and 4.x removed it.
        assert psettings.child_type == "INTERPOLATED"
        assert psettings.rendered_child_count == 40
        assert children_result["context"]["applied"]["rendered_child_count"] == 40
        assert children_result["context"]["skipped"] == []

    def test_child_nbr_is_rejected_rather_than_substituted(self):
        """child_nbr must never be silently written to another property."""
        obj = self._cube_with_particles()
        psettings = obj.modifiers["E2E System"].particle_system.settings

        children_mod = load_skill("blender-physics", "set_particle_children")
        # Blender's default rendered child count is 100, not 0, so the
        # assertion has to be relative to the value before the call rather
        # than a literal taken from the fixture.
        before = psettings.rendered_child_count
        before_type = psettings.child_type
        # Send child_nbr together with a sibling parameter: the rejection has
        # to be atomic, not write child_type and then fail.
        result = children_mod.set_particle_children(object_name=obj.name, child_type="SIMPLE", child_nbr=12)

        if hasattr(psettings, "child_nbr"):
            # Blender 3.x still has the display amount.
            assert result["success"] is True, result.get("error")
            assert psettings.child_nbr == 12
        else:
            assert result["success"] is False
            assert "child_nbr is not available" in result["message"].lower()
            assert "nothing was changed" in result["error"].lower()
            # Critically: nothing was written to the render amount instead, and
            # the sibling parameter was not half-applied either.
            assert psettings.rendered_child_count == before
            assert psettings.child_type == before_type

        bpy.ops.mesh.primitive_plane_add(size=0.2)
        instance = bpy.context.active_object
        instance.name = "E2E Instance"

        instance_mod = load_skill("blender-physics", "set_particle_instance")
        instance_result = instance_mod.set_particle_instance(
            object_name=obj.name,
            system_name="E2E System",
            instance_object_name="E2E Instance",
            show_emitter=False,
        )
        assert instance_result["success"] is True, instance_result.get("error")
        assert psettings.instance_object is instance
        assert instance_result["context"]["skipped"] == []

    def test_emitter_mode_round_trip(self):
        obj = self._cube_with_particles()
        psettings = obj.modifiers["E2E System"].particle_system.settings

        hair_mod = load_skill("blender-physics", "set_particle_hair")
        first = hair_mod.set_particle_hair(object_name=obj.name, system_name="E2E System", enabled=True)
        assert first["success"] is True, first.get("error")
        assert psettings.type == "HAIR"

        result = hair_mod.set_particle_hair(object_name=obj.name, system_name="E2E System", enabled=False)
        assert result["success"] is True
        assert psettings.type == "EMITTER"

    def test_bake_particle_system_honours_the_requested_range(self):
        """The operator bakes the scene range, so the scene must be narrowed."""
        obj = self._cube_with_particles()

        bake_mod = load_skill("blender-physics", "bake_particle_system")
        result = bake_mod.bake_particle_system(
            object_name=obj.name,
            system_name="E2E System",
            frame_start=1,
            frame_end=2,
        )
        assert result["success"] is True, result.get("error")
        assert result["context"]["operator_result"] == ["FINISHED"]
        assert result["context"]["scene_changes"] == {"frame_start": 1, "frame_end": 2}
        assert bpy.context.scene.frame_end == 2, "the scene range must be narrowed to bound the bake"
        assert obj.modifiers["E2E System"].particle_system.point_cache.frame_end == 2


def test_audit_cloth_motion(tmp_path):
    import hashlib

    _new_scene()
    scene = bpy.context.scene
    layer = bpy.context.view_layer
    for name in ("Panel", "Barrier"):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (0, 1, 0)], [], [(0, 1, 2)])
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
    panel = scene.objects["Panel"]
    barrier = scene.objects["Barrier"]
    for frame, z in [(1, -1), (2, 1)]:
        panel.location.z = z
        panel.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(2)
    tool = load_skill("blender-physics", "audit_cloth_motion").audit_cloth_motion
    args = ("Panel", ["Barrier"], 1, 2)
    assert not tool("Panel", ["Panel"], 1, 2)["success"]
    assert not tool("Panel", ["Barrier"], 1, 49)["success"]
    limited = tool(*args, max_tests=1)["context"]
    assert limited["status"] == "incomplete" and not limited["passed"]
    assert limited["reason"] == "pair_budget"
    contact = tool(*args)["context"]
    assert contact["status"] == "potential" and contact["complete"] and not contact["passed"]
    panel.hide_viewport = True
    hidden_obj = tool(*args)["context"]
    assert hidden_obj["status"] == "incomplete" and not hidden_obj["passed"]
    assert hidden_obj["reason"] == "hidden_object"
    panel.hide_viewport = False
    panel.hide_set(True, view_layer=layer)
    hidden_eye = tool(*args)["context"]
    assert hidden_eye["status"] == "incomplete" and not hidden_eye["passed"]
    assert hidden_eye["reason"] == "hidden_object"
    panel.hide_set(False, view_layer=layer)
    hidden_col = bpy.data.collections.new("HiddenGroup")
    scene.collection.children.link(hidden_col)
    scene.collection.objects.unlink(panel)
    hidden_col.objects.link(panel)
    hidden_col.hide_viewport = True
    col_hidden = tool(*args)["context"]
    assert col_hidden["status"] == "incomplete" and not col_hidden["passed"]
    assert col_hidden["reason"] == "hidden_object"
    hidden_col.hide_viewport = False
    panel.location.x = 5
    panel.animation_data_clear()
    separated = tool(*args)["context"]
    assert separated["status"] == "clear" and separated["passed"]
    assert scene.frame_current == 2 and panel.location.z == 1
    panel.modifiers.new("Cloth", "CLOTH")
    assert tool(*args)["context"]["reason"] == "embedded_bake_required"
    cloth = panel.modifiers["Cloth"]
    cloth.point_cache.frame_end = 2
    scene.frame_set(1)
    bpy.ops.ptcache.bake_all(bake=True)
    assert cloth.point_cache.is_baked
    assert tool(*args)["context"]["reason"] == "saved_scene_required"
    path = tmp_path / "cloth.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    dirty = bpy.data.is_dirty
    default = tool(*args)["context"]
    assert default["status"] == "incomplete" and not default["passed"]
    assert default["reason"] == "saved_scene_required"
    mismatch = tool(*args, expected_saved_sha256="0" * 64)["context"]
    assert mismatch["status"] == "incomplete" and not mismatch["passed"]
    assert mismatch["reason"] == "saved_digest_mismatch"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    saved = tool(*args, expected_saved_sha256=digest)["context"]
    assert saved["status"] == "clear" and saved["saved_sha256"] == digest, saved
    assert saved["scope"] == "saved_file" and saved["live_dirty"] == dirty
    assert cloth.point_cache.is_baked and bpy.data.is_dirty == dirty

    # Direct RNA mutation after save must still be refused without a pinned digest.
    barrier.location.x = 5.0
    rna_default = tool(*args)["context"]
    assert rna_default["status"] == "incomplete" and not rna_default["passed"]
    assert rna_default["reason"] == "saved_scene_required"

    # Baked Cloth positive crossing, hidden object/collection, and snapshot modifier allowlist.
    _new_scene()
    scene = bpy.context.scene
    cloth_mesh = bpy.data.meshes.new("ClothPanel")
    cloth_mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
    cloth_obj = bpy.data.objects.new("ClothPanel", cloth_mesh)
    cloth_obj.location.z = 0.25
    sub_col = bpy.data.collections.new("ClothCol")
    scene.collection.children.link(sub_col)
    sub_col.objects.link(cloth_obj)
    wall_mesh = bpy.data.meshes.new("Wall")
    wall_mesh.from_pydata([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], [], [(0, 1, 2, 3)])
    wall_obj = bpy.data.objects.new("Wall", wall_mesh)
    scene.collection.objects.link(wall_obj)
    cloth_mod = cloth_obj.modifiers.new("Cloth", "CLOTH")
    cloth_mod.point_cache.frame_start = 1
    cloth_mod.point_cache.frame_end = 15
    scene.frame_set(1)
    bpy.ops.ptcache.bake_all(bake=True)
    assert cloth_mod.point_cache.is_baked
    cross_path = tmp_path / "cloth_cross.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(cross_path))
    cross_digest = hashlib.sha256(cross_path.read_bytes()).hexdigest()
    cross_args = ("ClothPanel", ["Wall"], 1, 15)
    crossed = tool(*cross_args, expected_saved_sha256=cross_digest)["context"]
    assert crossed["status"] == "potential" and crossed["complete"] and not crossed["passed"], crossed

    cloth_obj.hide_viewport = True
    crossed_hidden = tool(*cross_args, expected_saved_sha256=cross_digest)["context"]
    assert crossed_hidden["status"] == "incomplete" and not crossed_hidden["passed"]
    assert crossed_hidden["reason"] == "hidden_object"
    cloth_obj.hide_viewport = False

    sub_col.hide_viewport = True
    crossed_col_hidden = tool(*cross_args, expected_saved_sha256=cross_digest)["context"]
    assert crossed_col_hidden["status"] == "incomplete" and not crossed_col_hidden["passed"]
    assert crossed_col_hidden["reason"] == "hidden_object"

    # Worker must also reject a hidden collection saved in the snapshot even when live is visible.
    col_hidden_path = tmp_path / "cloth_col_hidden.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(col_hidden_path))
    col_hidden_digest = hashlib.sha256(col_hidden_path.read_bytes()).hexdigest()
    sub_col.hide_viewport = False
    snap_col_hidden = tool(*cross_args, expected_saved_sha256=col_hidden_digest)["context"]
    assert snap_col_hidden["status"] == "incomplete" and not snap_col_hidden["passed"]
    assert snap_col_hidden["reason"] == "hidden_object"

    # Worker must re-verify modifier allowlist inside the reopened snapshot.
    disp = cloth_obj.modifiers.new("Disp", "DISPLACE")
    assert cloth_mod.point_cache.is_baked
    bypass_path = tmp_path / "cloth_bypass.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(bypass_path))
    bypass_digest = hashlib.sha256(bypass_path.read_bytes()).hexdigest()
    cloth_obj.modifiers.remove(disp)
    bypassed = tool(*cross_args, expected_saved_sha256=bypass_digest)["context"]
    assert bypassed["status"] == "incomplete" and not bypassed["passed"]
    assert bypassed["reason"] == "unsupported_modifier"


def test_reopened_contact_episode_reports_same_pair_in_both_ranges(tmp_path):
    """Use the same saved topology for the full range and the separated suffix."""
    from dcc_mcp_blender import _motion_worker

    _new_scene()
    mesh = bpy.data.meshes.new("ContactPanel")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)] * 2, [], [(0, 1, 2), (3, 4, 5)])
    panel = bpy.data.objects.new("ContactPanel", mesh)
    bpy.context.collection.objects.link(panel)
    panel.shape_key_add(name="Basis")
    gap = panel.shape_key_add(name="Gap")
    for index in range(3, 6):
        gap.data[index].co.z = 2
    for frame, value in ((9, 0), (10, 1), (11, 0)):
        gap.value = value
        gap.keyframe_insert("value", frame=frame)
    saved = tmp_path / "episode.blend"
    assert load_skill("blender-scene", "save_scene").save_scene(filepath=str(saved))["success"]
    assert load_skill("blender-scene", "open_scene").open_scene(filepath=str(saved))["success"]
    request = {
        "scene": bpy.context.scene.name,
        "layer": bpy.context.view_layer.name,
        "object_name": "ContactPanel",
        "colliders": [],
        "include_self_contact": True,
        "bakes": [],
        "frame_end": 11,
        "max_tests": 1000,
    }
    whole = _motion_worker.audit(dict(request, frame_start=9))
    suffix = _motion_worker.audit(dict(request, frame_start=10))
    assert whole["status"] == suffix["status"] == "potential"
    assert whole["self_contact"]["initial_mask"]["count"] == 1
    assert suffix["self_contact"]["initial_mask"]["count"] == 0
    for report in (whole, suffix):
        (hit,) = report["self_contact"]["strict_sampled_intersections"]["examples"]
        assert (hit["frame"], hit["face_a"], hit["face_b"]) == (11, 0, 1)
