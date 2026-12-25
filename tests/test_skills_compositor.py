"""Unit tests for the blender-compositor skill scripts (bpy mocked)."""

from __future__ import annotations

from pathlib import Path

import yaml

from dcc_mcp_blender._compositor_ops import resolve_compositor_node_type
from tests.conftest import load_and_call, make_mock_bpy

COMPOSITOR_PATH = "src/dcc_mcp_blender/skills/blender-compositor/tools.yaml"
SKILL = "blender-compositor"


# ---------------------------------------------------------------------------
# Fake compositor graph
# ---------------------------------------------------------------------------


class FakeSocket:
    def __init__(self, name, default_value=0.0, socket_type="VALUE"):
        self.name = name
        self.identifier = name
        self.default_value = default_value
        self.type = socket_type
        self.is_linked = False


class FakeSocketCollection:
    def __init__(self, sockets):
        self._sockets = list(sockets)

    def get(self, name):
        for socket in self._sockets:
            if socket.name == name or socket.identifier == name:
                return socket
        return None

    def __iter__(self):
        return iter(self._sockets)

    def __len__(self):
        return len(self._sockets)


RGBA = [0.0, 0.0, 0.0, 1.0]


# Socket layout for the node types the tests exercise. Nodes created through
# ``nodes.new`` mirror Blender's naming so wiring assertions stay realistic.
_NODE_SOCKETS = {
    "CompositorNodeRLayers": {"inputs": [], "outputs": [("Image", RGBA), ("Alpha", 1.0)]},
    "CompositorNodeComposite": {
        "inputs": [("Image", list(RGBA)), ("Alpha", 1.0)],
        "outputs": [],
    },
    "CompositorNodeViewer": {"inputs": [("Image", list(RGBA)), ("Alpha", 1.0)], "outputs": []},
    "CompositorNodeDenoise": {
        "inputs": [("Image", list(RGBA)), ("Normal", list(RGBA)), ("Albedo", list(RGBA))],
        "outputs": [("Image", list(RGBA))],
    },
    "CompositorNodeBlur": {
        "inputs": [("Size X", 0.0), ("Size Y", 0.0), ("Image", list(RGBA))],
        "outputs": [("Image", list(RGBA))],
    },
    "CompositorNodeGlare": {
        "inputs": [("Image", list(RGBA)), ("Mix", 0.0)],
        "outputs": [("Image", list(RGBA))],
    },
    "CompositorNodeMath": {"inputs": [("Value", 0.0)], "outputs": [("Value", 0.0)]},
}


class FakeNode:
    def __init__(self, bl_idname, name=None, inputs=(), outputs=()):
        self.bl_idname = bl_idname
        self.name = name or bl_idname
        self.label = ""
        self.type = bl_idname.replace("CompositorNode", "").upper()
        self.location = (0.0, 0.0)
        if not inputs and not outputs:
            layout = _NODE_SOCKETS.get(bl_idname, {})
            inputs = layout.get("inputs", ())
            outputs = layout.get("outputs", ())
        self.inputs = FakeSocketCollection(
            FakeSocket(entry[0], entry[1] if len(entry) > 1 else 0.0) for entry in inputs
        )
        self.outputs = FakeSocketCollection(
            FakeSocket(entry[0], entry[1] if len(entry) > 1 else 0.0) for entry in outputs
        )
        for socket in list(self.inputs) + list(self.outputs):
            socket._node = self  # noqa: SLF001 - back-reference for link endpoints


class FakeNodeCollection:
    def __init__(self, tree=None):
        self._nodes = []
        self._tree = tree

    def get(self, name):
        for node in self._nodes:
            if node.name == name:
                return node
        return None

    def new(self, type):  # noqa: A002 - Blender passes the id as ``type``
        node = FakeNode(type)
        self._nodes.append(node)
        return node

    def remove(self, node):
        # Blender cascades: dropping a node also drops every link touching it.
        if self._tree is not None:
            for link in list(self._tree.links):
                if link.from_node is node or link.to_node is node:
                    self._tree.links.remove(link)
        self._nodes.remove(node)

    def __iter__(self):
        return iter(self._nodes)

    def __len__(self):
        return len(self._nodes)


class FakeLink:
    def __init__(self, from_node, from_socket, to_node, to_socket):
        self.from_node = from_node
        self.from_socket = from_socket
        self.to_node = to_node
        self.to_socket = to_socket


class FakeLinkCollection:
    def __init__(self):
        self._links = []

    def new(self, from_socket, to_socket):
        link = FakeLink(
            _owner(from_socket),
            from_socket,
            _owner(to_socket),
            to_socket,
        )
        from_socket.is_linked = True
        to_socket.is_linked = True
        self._links.append(link)
        return link

    def remove(self, link):
        link.to_socket.is_linked = False
        self._links.remove(link)

    def __iter__(self):
        return iter(self._links)

    def __len__(self):
        return len(self._links)


def _owner(socket):
    """Return the node that owns *socket* (test helper, mirrors link endpoints)."""
    return socket._node  # noqa: SLF001 - set by FakeNode.__init__


class FakeNodeTree:
    def __init__(self):
        self.nodes = FakeNodeCollection()
        self.links = FakeLinkCollection()
        self.nodes._tree = self  # noqa: SLF001 - lets node removal cascade to links


class FakeScene:
    """Scene whose ``node_tree`` appears only once ``use_nodes`` is enabled."""

    def __init__(self, name="Scene"):
        self.name = name
        self._use_nodes = False
        self._node_tree = None

    @property
    def use_nodes(self):
        return self._use_nodes

    @use_nodes.setter
    def use_nodes(self, value):
        self._use_nodes = bool(value)
        if self._use_nodes and self._node_tree is None:
            self._node_tree = FakeNodeTree()

    @property
    def node_tree(self):
        return self._node_tree


class FakeSceneCollection:
    def __init__(self, scenes):
        self._scenes = list(scenes)

    def get(self, name):
        for scene in self._scenes:
            if scene.name == name:
                return scene
        return None

    def __iter__(self):
        return iter(self._scenes)

    def __len__(self):
        return len(self._scenes)


def _bpy_with_scene(scene):
    bpy = make_mock_bpy()
    bpy.context.scene = scene
    bpy.data.scenes = FakeSceneCollection([scene])
    return bpy


def _add_node(node_tree, node):
    node_tree.nodes._nodes.append(node)  # noqa: SLF001 - test fixture shortcut
    return node


def _call(script, bpy, **kwargs):
    return load_and_call(f"{SKILL}/scripts/{script}.py", bpy, **kwargs)


# ---------------------------------------------------------------------------
# Node type catalogue
# ---------------------------------------------------------------------------


def test_resolve_compositor_node_type_accepts_id_label_and_alias():
    assert resolve_compositor_node_type("CompositorNodeDenoise") == "CompositorNodeDenoise"
    assert resolve_compositor_node_type("Denoise") == "CompositorNodeDenoise"
    assert resolve_compositor_node_type("denoise") == "CompositorNodeDenoise"
    assert resolve_compositor_node_type("bloom") == "CompositorNodeGlare"
    assert resolve_compositor_node_type("ShaderNodeTexImage") is None
    assert resolve_compositor_node_type("") is None


def test_list_compositor_node_types_returns_catalog():
    result = _call("list_compositor_node_types", make_mock_bpy())
    assert result["success"] is True
    ids = {entry["id"] for entry in result["context"]["node_types"]}
    assert {"CompositorNodeRLayers", "CompositorNodeComposite", "CompositorNodeDenoise"}.issubset(ids)
    assert "input" in result["context"]["categories"]


def test_list_compositor_node_types_filters_by_category_and_search():
    result = _call("list_compositor_node_types", make_mock_bpy(), category="filter")
    assert result["success"] is True
    assert {entry["category"] for entry in result["context"]["node_types"]} == {"filter"}

    result = _call("list_compositor_node_types", make_mock_bpy(), search="cryptomatte")
    assert result["success"] is True
    assert [entry["id"] for entry in result["context"]["node_types"]] == [
        "CompositorNodeCryptomatte",
        "CompositorNodeCryptomatteV2",
    ]


def test_list_compositor_node_types_rejects_unknown_category():
    result = _call("list_compositor_node_types", make_mock_bpy(), category="nonsense")
    assert result["success"] is False
    assert "unknown" in result["message"].lower()


# ---------------------------------------------------------------------------
# Tree lifecycle
# ---------------------------------------------------------------------------


def test_setup_compositor_tree_enables_and_wires_default_template():
    scene = FakeScene()
    result = _call("setup_compositor_tree", _bpy_with_scene(scene))

    assert result["success"] is True
    assert scene.use_nodes is True
    assert result["context"]["template"] == "default"
    assert result["context"]["created_nodes"] == ["Render Layers", "Composite"]
    assert result["context"]["link"]["from_node"] == "Render Layers"
    assert result["context"]["link"]["to_node"] == "Composite"
    assert len(list(scene.node_tree.links)) == 1


def test_setup_compositor_tree_is_idempotent():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    _call("setup_compositor_tree", bpy)
    result = _call("setup_compositor_tree", bpy)

    assert result["success"] is True
    assert result["context"]["created_nodes"] == []
    assert result["context"]["link"] is None
    assert len(list(scene.node_tree.nodes)) == 2
    assert len(list(scene.node_tree.links)) == 1


def test_setup_compositor_tree_empty_template_creates_nothing():
    scene = FakeScene()
    result = _call("setup_compositor_tree", _bpy_with_scene(scene), template="empty")

    assert result["success"] is True
    assert result["context"]["created_nodes"] == []
    assert result["context"]["link"] is None
    assert len(list(scene.node_tree.nodes)) == 0


def test_setup_compositor_tree_clear_removes_existing_nodes():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    _call("setup_compositor_tree", bpy)
    result = _call("setup_compositor_tree", bpy, clear=True)

    assert result["success"] is True
    assert result["context"]["cleared_nodes"] == 2
    assert len(list(scene.node_tree.nodes)) == 2


def test_setup_compositor_tree_clear_reconnects_the_rebuilt_nodes():
    """Clearing must drop stale links, otherwise reconnecting silently no-ops."""
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    _call("setup_compositor_tree", bpy)
    result = _call("setup_compositor_tree", bpy, clear=True)

    link = result["context"]["link"]
    assert link is not None, "rebuilt tree must be wired back together"
    live = {node.name for node in scene.node_tree.nodes}
    assert link["from_node"] in live
    assert link["to_node"] in live
    assert len(list(scene.node_tree.links)) == 1


def test_setup_compositor_tree_ignores_an_unrelated_node_named_composite():
    """A renamed node must not be mistaken for the composite output node."""
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    _call("create_compositor_node", bpy, node_type="blur", name="Composite")

    result = _call("setup_compositor_tree", bpy)
    assert result["success"] is True

    nodes = {node.name: node for node in scene.node_tree.nodes}
    composite = next(node for node in nodes.values() if node.bl_idname == "CompositorNodeComposite")
    assert composite.name != "Composite", "Blender de-duplicates the preferred name"

    links = list(scene.node_tree.links)
    assert len(links) == 1
    assert links[0].to_node is composite
    assert links[0].to_node.bl_idname == "CompositorNodeComposite"
    assert result["context"]["link"]["to_node"] == composite.name


def test_setup_compositor_tree_rejects_unknown_template():
    result = _call("setup_compositor_tree", _bpy_with_scene(FakeScene()), template="fancy")
    assert result["success"] is False
    assert "template" in result["message"].lower()


def test_setup_compositor_tree_targets_named_scene():
    scene = FakeScene("Shot_010")
    result = _call("setup_compositor_tree", _bpy_with_scene(scene), scene_name="Shot_010")
    assert result["success"] is True
    assert result["context"]["scene_name"] == "Shot_010"


def test_setup_compositor_tree_rejects_unknown_scene():
    result = _call("setup_compositor_tree", _bpy_with_scene(FakeScene()), scene_name="Missing")
    assert result["success"] is False
    assert "scene not found" in result["message"].lower()


def test_set_compositor_enabled_toggles_use_nodes():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    assert _call("set_compositor_enabled", bpy)["context"]["use_nodes"] is True
    assert _call("set_compositor_enabled", bpy, enabled=False)["context"]["use_nodes"] is False


def test_clear_compositor_tree_removes_every_node():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    _call("setup_compositor_tree", bpy)
    result = _call("clear_compositor_tree", bpy)

    assert result["success"] is True
    assert result["context"]["removed_nodes"] == 2
    assert len(list(scene.node_tree.nodes)) == 0


def test_clear_compositor_tree_requires_enabled_compositor():
    result = _call("clear_compositor_tree", _bpy_with_scene(FakeScene()))
    assert result["success"] is False
    assert "not enabled" in result["message"].lower()


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


def _ready_scene():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    _call("setup_compositor_tree", bpy)
    return scene, bpy


def test_create_compositor_node_by_alias_creates_node():
    scene, bpy = _ready_scene()
    result = _call("create_compositor_node", bpy, node_type="denoise", name="Denoise Pass")

    assert result["success"] is True
    assert result["context"]["node_type"] == "CompositorNodeDenoise"
    assert result["context"]["node"]["name"] == "Denoise Pass"
    assert scene.node_tree.nodes.get("Denoise Pass") is not None


def test_create_compositor_node_accepts_id_label_and_location():
    _scene, bpy = _ready_scene()
    result = _call(
        "create_compositor_node",
        bpy,
        node_type="CompositorNodeGlare",
        name="Bloom",
        location=[300, -40],
    )
    assert result["success"] is True
    assert result["context"]["node"]["location"] == [300.0, -40.0]

    result = _call("create_compositor_node", bpy, node_type="Viewer")
    assert result["success"] is True
    assert result["context"]["node_type"] == "CompositorNodeViewer"


def test_create_compositor_node_enables_compositor_when_disabled():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    result = _call("create_compositor_node", bpy, node_type="math")

    assert result["success"] is True
    assert scene.use_nodes is True


def test_create_compositor_node_rejects_unknown_type():
    _scene, bpy = _ready_scene()
    result = _call("create_compositor_node", bpy, node_type="ShaderNodeTexImage")
    assert result["success"] is False
    assert "unsupported" in result["message"].lower()


def test_create_compositor_node_rejects_duplicate_name():
    _scene, bpy = _ready_scene()
    _call("create_compositor_node", bpy, node_type="blur", name="Blur")
    result = _call("create_compositor_node", bpy, node_type="blur", name="Blur")

    assert result["success"] is False
    assert "already exists" in result["message"].lower()


def test_create_compositor_node_rejects_bad_location_without_orphans():
    scene, bpy = _ready_scene()
    before = len(list(scene.node_tree.nodes))
    result = _call("create_compositor_node", bpy, node_type="blur", location=[1, 2, 3])

    assert result["success"] is False
    assert "location" in result["message"].lower()
    assert len(list(scene.node_tree.nodes)) == before, "rejected payload must not create a node"


def test_create_compositor_node_rejects_bad_location_even_when_disabled():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    result = _call("create_compositor_node", bpy, node_type="blur", location=[1, 2, 3])

    assert result["success"] is False
    assert scene.use_nodes is False, "validation happens before the scene is touched"


def test_delete_compositor_node_removes_node():
    scene, bpy = _ready_scene()
    _call("create_compositor_node", bpy, node_type="denoise", name="Denoise Pass")
    result = _call("delete_compositor_node", bpy, node_name="Denoise Pass")

    assert result["success"] is True
    assert scene.node_tree.nodes.get("Denoise Pass") is None


def test_delete_compositor_node_reports_missing_node():
    _scene, bpy = _ready_scene()
    result = _call("delete_compositor_node", bpy, node_name="Ghost")
    assert result["success"] is False
    assert "not found" in result["message"].lower()


# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------


def _scene_with_denoise():
    scene, bpy = _ready_scene()
    _add_node(scene.node_tree, FakeNode("CompositorNodeDenoise", name="Denoise Pass"))
    return scene, bpy


def test_connect_compositor_nodes_links_sockets():
    scene, bpy = _scene_with_denoise()
    _call("disconnect_compositor_nodes", bpy, from_node="Render Layers", to_node="Composite")

    result = _call(
        "connect_compositor_nodes",
        bpy,
        from_node="Render Layers",
        from_socket="Image",
        to_node="Denoise Pass",
        to_socket="Image",
    )
    assert result["success"] is True
    assert result["context"]["link"]["to_node"] == "Denoise Pass"

    result = _call(
        "connect_compositor_nodes",
        bpy,
        from_node="Denoise Pass",
        from_socket="Image",
        to_node="Composite",
        to_socket="Image",
    )
    assert result["success"] is True
    assert len(list(scene.node_tree.links)) == 2


def test_connect_compositor_nodes_reports_unknown_socket():
    _scene, bpy = _scene_with_denoise()
    result = _call(
        "connect_compositor_nodes",
        bpy,
        from_node="Denoise Pass",
        from_socket="Nope",
        to_node="Composite",
        to_socket="Image",
    )
    assert result["success"] is False
    assert "output socket not found" in result["message"].lower()


def test_connect_compositor_nodes_reports_unknown_node():
    _scene, bpy = _scene_with_denoise()
    result = _call(
        "connect_compositor_nodes",
        bpy,
        from_node="Ghost",
        from_socket="Image",
        to_node="Composite",
        to_socket="Image",
    )
    assert result["success"] is False
    assert "node not found" in result["message"].lower()


def test_disconnect_compositor_nodes_by_endpoints_and_id():
    scene, bpy = _ready_scene()
    result = _call("disconnect_compositor_nodes", bpy, from_node="Render Layers", to_node="Composite")
    assert result["success"] is True
    assert result["context"]["count"] == 1
    assert len(list(scene.node_tree.links)) == 0

    _call(
        "connect_compositor_nodes",
        bpy,
        from_node="Render Layers",
        from_socket="Image",
        to_node="Composite",
        to_socket="Image",
    )
    links = _call("list_compositor_node_links", bpy)["context"]["links"]
    result = _call("disconnect_compositor_nodes", bpy, link_id=links[0]["id"])
    assert result["success"] is True
    assert len(list(scene.node_tree.links)) == 0


def test_disconnect_compositor_nodes_requires_criteria():
    _scene, bpy = _ready_scene()
    result = _call("disconnect_compositor_nodes", bpy)
    assert result["success"] is False
    assert "criteria" in result["message"].lower()


def test_disconnect_compositor_nodes_reports_no_match():
    _scene, bpy = _ready_scene()
    result = _call("disconnect_compositor_nodes", bpy, to_node="Ghost")
    assert result["success"] is False
    assert "no matching" in result["message"].lower()


def test_list_compositor_node_links_returns_links():
    _scene, bpy = _ready_scene()
    result = _call("list_compositor_node_links", bpy)

    assert result["success"] is True
    assert result["context"]["count"] == 1
    assert result["context"]["links"][0]["from_node"] == "Render Layers"


def test_list_compositor_node_links_requires_enabled_compositor():
    result = _call("list_compositor_node_links", _bpy_with_scene(FakeScene()))
    assert result["success"] is False
    assert "not enabled" in result["message"].lower()


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------


def test_set_compositor_node_value_updates_socket():
    scene, bpy = _scene_with_denoise()
    _add_node(scene.node_tree, FakeNode("CompositorNodeBlur", name="Blur"))
    result = _call("set_compositor_node_value", bpy, node_name="Blur", socket="Size X", value=12.5)

    assert result["success"] is True
    assert result["context"]["value"] == 12.5
    assert scene.node_tree.nodes.get("Blur").inputs.get("Size X").default_value == 12.5


def test_set_compositor_node_value_reports_unknown_socket():
    _scene, bpy = _scene_with_denoise()
    result = _call("set_compositor_node_value", bpy, node_name="Denoise Pass", socket="Nope", value=1)
    assert result["success"] is False
    assert "input socket not found" in result["message"].lower()


def test_set_compositor_node_value_flags_linked_sockets():
    scene, bpy = _ready_scene()
    # "Image" on Composite is linked to Render Layers by the default template.
    result = _call(
        "set_compositor_node_value",
        bpy,
        node_name="Composite",
        socket="Image",
        value=[0.1, 0.2, 0.3],
    )
    assert result["success"] is True
    assert result["context"]["is_linked"] is True
    assert result["context"]["value"] == [0.1, 0.2, 0.3, 1.0]


def test_get_compositor_node_value_reads_all_sockets():
    scene, bpy = _scene_with_denoise()
    result = _call("get_compositor_node_value", bpy, node_name="Denoise Pass")

    assert result["success"] is True
    assert [entry["name"] for entry in result["context"]["inputs"]] == ["Image", "Normal", "Albedo"]
    assert [entry["name"] for entry in result["context"]["outputs"]] == ["Image"]


def test_get_compositor_node_value_reads_single_socket():
    scene, bpy = _scene_with_denoise()
    _call("set_compositor_node_value", bpy, node_name="Denoise Pass", socket="Image", value=[0.2, 0.4, 0.6])
    result = _call("get_compositor_node_value", bpy, node_name="Denoise Pass", socket="Image")

    assert result["success"] is True
    assert result["context"]["value"][:3] == [0.2, 0.4, 0.6]


def test_get_compositor_node_value_reports_unknown_node():
    _scene, bpy = _ready_scene()
    result = _call("get_compositor_node_value", bpy, node_name="Ghost")
    assert result["success"] is False
    assert "not found" in result["message"].lower()


def test_read_tools_do_not_enable_the_compositor():
    scene = FakeScene()
    bpy = _bpy_with_scene(scene)
    result = _call("get_compositor_node_value", bpy, node_name="Composite")

    assert result["success"] is False
    assert scene.use_nodes is False


# ---------------------------------------------------------------------------
# Tool contract
# ---------------------------------------------------------------------------


def test_tools_yaml_declares_tools():
    doc = yaml.safe_load(Path(COMPOSITOR_PATH).read_text(encoding="utf-8"))
    tools = {tool["name"]: tool for tool in doc["tools"]}
    assert {
        "setup_compositor_tree",
        "set_compositor_enabled",
        "clear_compositor_tree",
        "create_compositor_node",
        "delete_compositor_node",
        "connect_compositor_nodes",
        "disconnect_compositor_nodes",
        "set_compositor_node_value",
        "get_compositor_node_value",
        "list_compositor_node_links",
        "list_compositor_node_types",
        "get_compositor_summary",
        "configure_compositor_node",
        "set_compositor_mute",
        "list_compositor_node_groups",
        "create_compositor_node_group",
        "assign_compositor_node_group",
    }.issubset(tools)
    for tool in tools.values():
        assert tool["execution"] == "sync"
        assert tool["affinity"] == "main"
        assert "annotations" in tool
        source = Path("src/dcc_mcp_blender/skills") / SKILL / tool["source_file"]
        assert source.is_file(), f"missing source script: {source}"


def test_read_only_tools_are_flagged_read_only():
    doc = yaml.safe_load(Path(COMPOSITOR_PATH).read_text(encoding="utf-8"))
    tools = {tool["name"]: tool for tool in doc["tools"]}
    for name in (
        "get_compositor_node_value",
        "list_compositor_node_links",
        "list_compositor_node_types",
        "get_compositor_summary",
        "list_compositor_node_groups",
    ):
        assert tools[name]["read_only"] is True
        assert tools[name]["annotations"]["read_only_hint"] is True


def test_destructive_flags_match_actual_side_effects():
    """setup_compositor_tree(clear=true) wipes the graph, so it is destructive.

    Guards the shared YAML anchor: setup_compositor_tree must own its
    annotations block so the non-destructive tools that reuse
    ``*mutating_idempotent_annotations`` keep ``destructive_hint: false``.
    """
    doc = yaml.safe_load(Path(COMPOSITOR_PATH).read_text(encoding="utf-8"))
    tools = {tool["name"]: tool for tool in doc["tools"]}

    destructive = {
        "setup_compositor_tree",
        "clear_compositor_tree",
        "delete_compositor_node",
        "disconnect_compositor_nodes",
    }
    for name, tool in tools.items():
        assert tool["destructive"] is (name in destructive), name
        assert tool["annotations"]["destructive_hint"] is (name in destructive), name


# ---------------------------------------------------------------------------
# Summary, configure, mute, and node group management
# ---------------------------------------------------------------------------


class _FakeInterface:
    def __init__(self):
        self.items_tree = []

    def new_socket(self, name, in_out, socket_type):
        from types import SimpleNamespace

        sock = SimpleNamespace(
            name=name,
            in_out=in_out,
            socket_type=socket_type,
            item_type="SOCKET",
            identifier=f"{in_out}_{name}",
        )
        self.items_tree.append(sock)
        return sock


class _FakeGroupNodes(FakeNodeCollection):
    def new(self, type):  # noqa: A002
        node = super().new(type)
        if type == "NodeGroupInput":
            node.outputs = FakeSocketCollection(
                FakeSocket(s.name, list(RGBA)) for s in self._tree.interface.items_tree if s.in_out == "INPUT"
            )
            for sock in node.outputs:
                sock._node = node  # noqa: SLF001
        elif type == "NodeGroupOutput":
            node.inputs = FakeSocketCollection(
                FakeSocket(s.name, list(RGBA)) for s in self._tree.interface.items_tree if s.in_out == "OUTPUT"
            )
            for sock in node.inputs:
                sock._node = node  # noqa: SLF001
        return node


class _FakeGroupTree(FakeNodeTree):
    def __init__(self, name, bl_idname="CompositorNodeTree"):
        super().__init__()
        self.name = name
        self.bl_idname = bl_idname
        self.nodes = _FakeGroupNodes(self)
        self.interface = _FakeInterface()
        self.users = 1
        self.library = None
        self.override_library = None


class _FakeGroupCollection:
    def __init__(self, items=()):
        self._items = list(items)

    def get(self, name):
        for item in self._items:
            if item.name == name:
                return item
        return None

    def new(self, name, type):  # noqa: A002
        group = _FakeGroupTree(name, bl_idname=type)
        self._items.append(group)
        return group

    def remove(self, group):
        self._items.remove(group)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class _FakeNamedCollection:
    def __init__(self, items=()):
        self._items = list(items)

    def get(self, name):
        for item in self._items:
            if item.name == name:
                return item
        return None

    def __iter__(self):
        return iter(self._items)


def _summary_scene(name="Scene", use_nodes=True):
    from types import SimpleNamespace

    scene = FakeScene(name=name)
    scene.use_nodes = use_nodes
    scene.view_layers = [
        SimpleNamespace(name="ViewLayer", use_pass_combined=True, use_pass_z=True, use_pass_normal=False)
    ]
    return scene


def test_get_compositor_summary_healthy_and_routing_failures():
    from types import SimpleNamespace

    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    bpy.context.view_layer = scene.view_layers[0]
    bpy.data.node_groups = _FakeGroupCollection()

    assert _call("setup_compositor_tree", bpy)["success"] is True
    healthy = _call("get_compositor_summary", bpy)
    assert healthy["success"] is True
    ctx = healthy["context"]
    assert ctx["graph_kind"] == "compositor"
    assert ctx["api_mode"] == "legacy_4x"
    assert ctx["active_view_layer"]["name"] == "ViewLayer"
    assert "use_pass_z" in ctx["active_view_layer"]["enabled_passes"]
    assert len(ctx["render_layers"]) == 1
    assert len(ctx["output_nodes"]) == 1
    assert ctx["routing_issues"] == []

    # Introduce scene mismatch, muted output, muted link, and invalid group tree.
    other = FakeScene(name="OtherScene")
    rl = scene.node_tree.nodes.get("Render Layers")
    rl.scene = other
    comp_node = scene.node_tree.nodes.get("Composite")
    comp_node.mute = True
    for link in scene.node_tree.links:
        link.is_muted = True
    group_node = FakeNode("CompositorNodeGroup", name="BadGroup")
    group_node.node_tree = SimpleNamespace(name="ShaderMat", bl_idname="ShaderNodeTree")
    _add_node(scene.node_tree, group_node)
    empty_group = FakeNode("CompositorNodeGroup", name="EmptyGroup")
    empty_group.node_tree = None
    _add_node(scene.node_tree, empty_group)

    broken = _call("get_compositor_summary", bpy)
    assert broken["success"] is True
    codes = {item["code"] for item in broken["context"]["routing_issues"]}
    assert {
        "render_layer_scene_mismatch",
        "muted_output_node",
        "muted_output_link",
        "invalid_group_tree_type",
        "missing_group_tree",
    }.issubset(codes)
    assert "Composite" in broken["context"]["muted_nodes"]
    assert len(broken["context"]["muted_links"]) == 1


def test_get_compositor_summary_without_tree():
    scene = _summary_scene(use_nodes=False)
    bpy = _bpy_with_scene(scene)
    result = _call("get_compositor_summary", bpy)
    assert result["success"] is True
    codes = {item["code"] for item in result["context"]["routing_issues"]}
    assert {"compositor_disabled", "missing_compositor_tree"}.issubset(codes)


def test_configure_compositor_node_validates_and_applies():
    from types import SimpleNamespace

    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    bpy.data.node_groups = _FakeGroupCollection()
    img = SimpleNamespace(name="Plate.png")
    bpy.data.images = _FakeNamedCollection([img])

    _call("setup_compositor_tree", bpy)
    img_node = FakeNode("CompositorNodeImage", name="PlateNode")
    img_node.image = None
    img_node.mute = False
    img_node.use_clamp = False
    _add_node(scene.node_tree, img_node)

    # Atomic rejection: unknown property must not apply valid sibling property.
    bad = _call(
        "configure_compositor_node",
        bpy,
        node_name="PlateNode",
        properties={"label": "ShouldNotStick", "nonexistent_prop": 123},
    )
    assert bad["success"] is False
    assert img_node.label == ""

    # Blocked read-only property.
    blocked = _call("configure_compositor_node", bpy, node_name="PlateNode", properties={"bl_idname": "Foo"})
    assert blocked["success"] is False

    # Missing image datablock.
    missing_img = _call("configure_compositor_node", bpy, node_name="PlateNode", properties={"image": "Nope.png"})
    assert missing_img["success"] is False

    # Happy path with datablock, location, mute, and scalar property.
    ok = _call(
        "configure_compositor_node",
        bpy,
        node_name="PlateNode",
        properties={
            "label": "Main Plate",
            "image": "Plate.png",
            "location": [100, -50],
            "mute": True,
            "use_clamp": True,
        },
    )
    assert ok["success"] is True, ok
    assert ok["context"]["applied"]["image"] == "Plate.png"
    assert ok["context"]["applied"]["location"] == [100.0, -50.0]
    assert ok["context"]["applied"]["mute"] is True
    assert ok["context"]["applied"]["use_clamp"] is True


def test_set_compositor_mute_node_and_link():
    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    _call("setup_compositor_tree", bpy)

    assert _call("set_compositor_mute", bpy, muted=True)["success"] is False
    assert (
        _call("set_compositor_mute", bpy, muted=True, node_name="Composite", from_node="Render Layers")["success"]
        is False
    )
    assert _call("set_compositor_mute", bpy, muted=True, node_name="MissingNode")["success"] is False

    muted_node = _call("set_compositor_mute", bpy, muted=True, node_name="Composite")
    assert muted_node["success"] is True
    assert muted_node["context"]["muted"] is True
    assert scene.node_tree.nodes.get("Composite").mute is True

    muted_link = _call("set_compositor_mute", bpy, muted=True, from_node="Render Layers", to_node="Composite")
    assert muted_link["success"] is True
    assert muted_link["context"]["count"] == 1
    assert next(iter(scene.node_tree.links)).is_muted is True

    unmuted_link = _call("set_compositor_mute", bpy, muted=False, link_id=muted_link["context"]["links"][0]["id"])
    assert unmuted_link["success"] is True
    assert next(iter(scene.node_tree.links)).is_muted is False

    assert _call("set_compositor_mute", bpy, muted=True, from_node="NoSuchNode")["success"] is False


def test_compositor_node_groups_create_list_assign_and_guards():
    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    shader_group = _FakeGroupTree("MatGroup", bl_idname="ShaderNodeTree")
    geom_group = _FakeGroupTree("GeoGroup", bl_idname="GeometryNodeTree")
    bpy.data.node_groups = _FakeGroupCollection([shader_group, geom_group])

    _call("setup_compositor_tree", bpy)
    group_node = FakeNode("CompositorNodeGroup", name="MyGroup")
    group_node.node_tree = None
    _add_node(scene.node_tree, group_node)

    # list_compositor_node_groups must exclude shader and geometry groups.
    listed = _call("list_compositor_node_groups", bpy)
    assert listed["success"] is True
    assert listed["context"]["count"] == 0

    # Invalid assign_to_node type must not create an orphan group.
    bad_assign = _call("create_compositor_node_group", bpy, name="OrphanCheck", assign_to_node="Composite")
    assert bad_assign["success"] is False
    assert bpy.data.node_groups.get("OrphanCheck") is None

    # Create and assign valid compositor node group with passthrough wiring.
    created = _call(
        "create_compositor_node_group",
        bpy,
        name="GradeGroup",
        inputs=[{"name": "Image", "type": "color"}, {"name": "Mix", "type": "float"}],
        outputs=[{"name": "Image", "type": "color"}],
        assign_to_node="MyGroup",
    )
    assert created["success"] is True, created
    assert created["context"]["passthrough_wired"] is True
    assert created["context"]["assigned_to_node"] == "MyGroup"
    assert group_node.node_tree.name == "GradeGroup"

    listed_after = _call("list_compositor_node_groups", bpy)
    assert [item["name"] for item in listed_after["context"]["node_groups"]] == ["GradeGroup"]

    # Duplicate name fails cleanly.
    dup = _call("create_compositor_node_group", bpy, name="GradeGroup")
    assert dup["success"] is False

    # Assigning shader/geometry groups must fail.
    assert _call("assign_compositor_node_group", bpy, node_name="MyGroup", group_name="MatGroup")["success"] is False
    assert _call("assign_compositor_node_group", bpy, node_name="MyGroup", group_name="GeoGroup")["success"] is False

    # Direct cycle must fail.
    bpy.data.node_groups._items.append(scene.node_tree)
    scene.node_tree.name = "SceneTree"
    scene.node_tree.bl_idname = "CompositorNodeTree"
    assert _call("assign_compositor_node_group", bpy, node_name="MyGroup", group_name="SceneTree")["success"] is False

    # Transitive cycle must fail.
    outer = bpy.data.node_groups.new("Outer", "CompositorNodeTree")
    nested = FakeNode("CompositorNodeGroup", name="Nested")
    nested.node_tree = scene.node_tree
    _add_node(outer, nested)
    assert _call("assign_compositor_node_group", bpy, node_name="MyGroup", group_name="Outer")["success"] is False


def test_get_compositor_summary_checks_primary_output_socket_only():
    from types import SimpleNamespace

    # Blender 4.x: secondary input (Alpha) linked while Image is unlinked.
    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    bpy.context.view_layer = scene.view_layers[0]
    bpy.data.node_groups = _FakeGroupCollection()
    _call("setup_compositor_tree", bpy)
    _call("disconnect_compositor_nodes", bpy, from_node="Render Layers", to_node="Composite")
    rl = scene.node_tree.nodes.get("Render Layers")
    comp = scene.node_tree.nodes.get("Composite")
    alpha_sock = FakeSocket("Alpha", 1.0)
    alpha_sock._node = comp  # noqa: SLF001
    comp.inputs = FakeSocketCollection(list(comp.inputs) + [alpha_sock])
    scene.node_tree.links.new(rl.outputs.get("Image"), comp.inputs.get("Alpha"))

    res = _call("get_compositor_summary", bpy)
    assert "unlinked_output" in {item["code"] for item in res["context"]["routing_issues"]}

    # Muted Image link must still warn even when secondary Alpha link is unmuted.
    muted_link = scene.node_tree.links.new(rl.outputs.get("Image"), comp.inputs.get("Image"))
    muted_link.is_muted = True
    res_muted = _call("get_compositor_summary", bpy)
    assert "muted_output_link" in {item["code"] for item in res_muted["context"]["routing_issues"]}

    # Blender 5.x: NodeGroupOutput with duplicate names/different identifiers.
    modern_tree = _FakeGroupTree("ModernComp", bl_idname="CompositorNodeTree")
    first_out = modern_tree.interface.new_socket("Image", "OUTPUT", "NodeSocketColor")
    second_out = modern_tree.interface.new_socket("Image", "OUTPUT", "NodeSocketColor")
    first_out.identifier = "Socket_0"
    second_out.identifier = "Socket_1"
    modern_rl = FakeNode("CompositorNodeRLayers", name="Render Layers")
    modern_out = FakeNode("NodeGroupOutput", name="Group Output")
    modern_out.is_active_output = True
    sock0 = FakeSocket("Image", list(RGBA))
    sock0.identifier = "Socket_0"
    sock0._node = modern_out  # noqa: SLF001
    sock1 = FakeSocket("Image", list(RGBA))
    sock1.identifier = "Socket_1"
    sock1._node = modern_out  # noqa: SLF001
    modern_out.inputs = FakeSocketCollection([sock0, sock1])
    _add_node(modern_tree, modern_rl)
    _add_node(modern_tree, modern_out)
    modern_tree.links.new(modern_rl.outputs.get("Image"), sock1)

    modern_scene = _summary_scene(name="ModernScene", use_nodes=False)
    modern_scene.compositing_node_group = modern_tree
    modern_scene.render = SimpleNamespace(use_compositing=True)
    modern_bpy = _bpy_with_scene(modern_scene)
    modern_bpy.app.version = (5, 2, 0)
    modern_bpy.context.view_layer = modern_scene.view_layers[0]
    modern_bpy.data.node_groups = _FakeGroupCollection([modern_tree])

    modern_res = _call("get_compositor_summary", modern_bpy)
    assert "unlinked_output" in {item["code"] for item in modern_res["context"]["routing_issues"]}

    # Empty 5.x output interface must not crash with IndexError.
    empty_tree = _FakeGroupTree("EmptyComp", bl_idname="CompositorNodeTree")
    empty_out = FakeNode("NodeGroupOutput", name="Group Output")
    empty_out.is_active_output = True
    _add_node(empty_tree, empty_out)
    modern_scene.compositing_node_group = empty_tree
    empty_res = _call("get_compositor_summary", modern_bpy)
    assert empty_res["success"] is True
    assert "unlinked_output" in {item["code"] for item in empty_res["context"]["routing_issues"]}


def test_configure_compositor_node_serializes_arrays_and_rolls_back():
    import json
    from types import SimpleNamespace

    class _BlenderArray:
        def __init__(self, values):
            self._values = list(values)

        def __iter__(self):
            return iter(self._values)

    class _StrictNode(FakeNode):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._dimensions = _BlenderArray([160.0, 80.0])
            self._color = _BlenderArray([0.1, 0.2, 0.3])
            self.image = None
            self.bl_rna = SimpleNamespace(
                properties={
                    "dimensions": SimpleNamespace(is_readonly=True, type="FLOAT"),
                    "color": SimpleNamespace(is_readonly=False, type="FLOAT"),
                    "mode": SimpleNamespace(
                        is_readonly=False,
                        type="ENUM",
                        enum_items=[
                            SimpleNamespace(identifier="A"),
                            SimpleNamespace(identifier="B"),
                        ],
                    ),
                }
            )
            self._mode = "A"
            self.fail_on_write = False

        @property
        def dimensions(self):
            return self._dimensions

        @property
        def color(self):
            return self._color

        @color.setter
        def color(self, value):
            if self.fail_on_write:
                raise RuntimeError("boom")
            self._color = _BlenderArray(value)

        @property
        def mode(self):
            return self._mode

        @mode.setter
        def mode(self, value):
            self._mode = value

    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    orig_img = SimpleNamespace(name="Original.png")
    new_img = SimpleNamespace(name="Replacement.png")
    bpy.data.images = _FakeNamedCollection([orig_img, new_img])
    bpy.data.node_groups = _FakeGroupCollection()
    _call("setup_compositor_tree", bpy)
    strict = _StrictNode("CompositorNodeImage", name="StrictNode")
    strict.image = orig_img
    _add_node(scene.node_tree, strict)

    # Read-only RNA property must fail before writing image.
    ro = _call(
        "configure_compositor_node",
        bpy,
        node_name="StrictNode",
        properties={"image": "Replacement.png", "dimensions": [1, 2]},
    )
    assert ro["success"] is False
    assert strict.image is orig_img

    # Invalid enum identifier must fail before writing image.
    bad_enum = _call(
        "configure_compositor_node",
        bpy,
        node_name="StrictNode",
        properties={"image": "Replacement.png", "mode": "NOPE"},
    )
    assert bad_enum["success"] is False
    assert strict.image is orig_img

    # Exception in later setter must roll back earlier writes.
    strict.fail_on_write = True
    failed = _call(
        "configure_compositor_node",
        bpy,
        node_name="StrictNode",
        properties={"image": "Replacement.png", "label": "Changed", "color": [0.4, 0.5, 0.6]},
    )
    assert failed["success"] is False
    assert strict.image is orig_img
    assert strict.label == ""

    # Array readback must be JSON-serializable.
    strict.fail_on_write = False
    ok = _call("configure_compositor_node", bpy, node_name="StrictNode", properties={"color": [0.4, 0.5, 0.6]})
    assert ok["success"] is True, ok
    assert ok["context"]["applied"]["color"] == [0.4, 0.5, 0.6]
    json.dumps(ok)


def test_mutating_node_ops_do_not_enable_disabled_legacy_compositor():
    scene = _summary_scene(use_nodes=False)
    bpy = _bpy_with_scene(scene)
    bpy.data.node_groups = _FakeGroupCollection()

    assert _call("configure_compositor_node", bpy, node_name="Missing", properties={"label": "X"})["success"] is False
    assert scene.use_nodes is False

    assert _call("create_compositor_node_group", bpy, name="NoEnable", assign_to_node="Missing")["success"] is False
    assert scene.use_nodes is False
    assert bpy.data.node_groups.get("NoEnable") is None

    assert _call("assign_compositor_node_group", bpy, node_name="Missing", group_name="Any")["success"] is False
    assert scene.use_nodes is False


def test_list_compositor_node_groups_reports_missing_scene_name():
    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    bpy.data.node_groups = _FakeGroupCollection([_FakeGroupTree("G1")])

    missing = _call("list_compositor_node_groups", bpy, scene_name="Missing")
    assert missing["success"] is False
    assert "scene not found" in missing["message"].lower()

    bpy.context.scene = None
    global_list = _call("list_compositor_node_groups", bpy)
    assert global_list["success"] is True
    assert global_list["context"]["count"] == 1


def test_create_compositor_node_group_checks_sockets_and_passthrough_rollback(monkeypatch):
    from dcc_mcp_blender import _compositor_ops

    scene = _summary_scene()
    bpy = _bpy_with_scene(scene)
    bpy.data.node_groups = _FakeGroupCollection()
    _call("setup_compositor_tree", bpy)
    group_node = FakeNode("CompositorNodeGroup", name="TargetGroup")
    group_node.node_tree = None
    _add_node(scene.node_tree, group_node)

    # Socket creation failure must roll back and leave TargetGroup unassigned.
    monkeypatch.setattr(_compositor_ops, "_add_group_socket", lambda *_args, **_kwargs: None)
    failed = _call("create_compositor_node_group", bpy, name="FailSock", assign_to_node="TargetGroup")
    assert failed["success"] is False
    assert bpy.data.node_groups.get("FailSock") is None
    assert group_node.node_tree is None

    # Failed passthrough node creation must roll back and leave TargetGroup unassigned.
    monkeypatch.undo()
    monkeypatch.setattr(_compositor_ops, "_ensure_group_node", lambda *_args, **_kwargs: None)
    failed_wire = _call(
        "create_compositor_node_group", bpy, name="FailWire", passthrough=True, assign_to_node="TargetGroup"
    )
    assert failed_wire["success"] is False
    assert bpy.data.node_groups.get("FailWire") is None
    assert group_node.node_tree is None


def test_assign_other_scene_root_compositor_tree_rejected():
    from types import SimpleNamespace

    tree_a = _FakeGroupTree("SceneATree", bl_idname="CompositorNodeTree")
    tree_b = _FakeGroupTree("SceneBTree", bl_idname="CompositorNodeTree")
    group_node = FakeNode("CompositorNodeGroup", name="GroupNode")
    group_node.node_tree = None
    _add_node(tree_a, group_node)

    scene_a = _summary_scene(name="SceneA", use_nodes=False)
    scene_a.compositing_node_group = tree_a
    scene_a.render = SimpleNamespace(use_compositing=True)
    scene_b = _summary_scene(name="SceneB", use_nodes=False)
    scene_b.compositing_node_group = tree_b
    scene_b.render = SimpleNamespace(use_compositing=True)

    bpy = _bpy_with_scene(scene_a)
    bpy.app.version = (5, 2, 0)
    bpy.data.scenes = _FakeNamedCollection([scene_a, scene_b])
    bpy.data.node_groups = _FakeGroupCollection([tree_a, tree_b])

    res_assign = _call("assign_compositor_node_group", bpy, node_name="GroupNode", group_name="SceneBTree")
    assert res_assign["success"] is False
    assert group_node.node_tree is None

    res_cfg = _call("configure_compositor_node", bpy, node_name="GroupNode", properties={"node_tree": "SceneBTree"})
    assert res_cfg["success"] is False
    assert group_node.node_tree is None
