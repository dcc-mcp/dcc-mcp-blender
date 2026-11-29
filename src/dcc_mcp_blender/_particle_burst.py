"""A scrubbable, seeded ballistic particle field using editable Geometry Nodes."""

from dcc_mcp_core.skill import skill_error, skill_success


def build_group(group):
    interface = group.interface
    interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")

    def control(name, socket_type, initial, minimum=None, maximum=None):
        socket = interface.new_socket(name=name, in_out="INPUT", socket_type=socket_type)
        socket.default_value = initial
        if minimum is not None:
            socket.min_value = minimum
        if maximum is not None:
            socket.max_value = maximum

    control("Count", "NodeSocketInt", 1, 1, 100000)
    control("Start Seconds", "NodeSocketFloat", 0)
    control("Emission Seconds", "NodeSocketFloat", 0, 0)
    control("Lifetime Seconds", "NodeSocketFloat", 1, 0)
    control("Seed", "NodeSocketInt", 0)
    control("Velocity Min", "NodeSocketVector", (0, 0, 0))
    control("Velocity Max", "NodeSocketVector", (0, 0, 0))
    control("Acceleration", "NodeSocketVector", (0, 0, 0))
    control("Angular Velocity", "NodeSocketVector", (0, 0, 0))
    control("Scale", "NodeSocketFloat", 1, 0)

    def node(kind, label, x, y):
        item = group.nodes.new(kind)
        item.label = label
        item.location = (x, y)
        return item

    link = group.links.new
    inputs = node("NodeGroupInput", "Emitter controls", -1000, 0).outputs
    index = node("GeometryNodeInputIndex", "Particle index", -1000, 440).outputs[0]
    clock = node("GeometryNodeInputSceneTime", "Timeline", -1000, 720).outputs["Seconds"]
    line = node("GeometryNodeMeshLine", "Emission sites", -200, -400)
    link(inputs["Count"], line.inputs["Count"])
    line.inputs["Offset"].default_value = (0, 0, 0)

    def scalar(op, label, x, y, a, b):
        item = node("ShaderNodeMath", label, x, y)
        item.operation = op
        link(a, item.inputs[0])
        link(b, item.inputs[1])
        return item.outputs[0]

    def scale(vector, factor, label, x, y):
        item = node("ShaderNodeVectorMath", label, x, y)
        item.operation = "SCALE"
        link(vector, item.inputs[0])
        link(factor, item.inputs["Scale"])
        return item.outputs["Vector"]

    def random_field(data_type, seed, low, high, label, x, y):
        item = node("FunctionNodeRandomValue", label, x, y)
        item.data_type = data_type
        sockets = {pin.name: pin for pin in item.inputs if pin.enabled}
        link(index, sockets["ID"])
        link(seed, sockets["Seed"])
        if low is None:
            sockets["Min"].default_value = 0.0
        else:
            link(low, sockets["Min"])
        link(high, sockets["Max"])
        return next(pin for pin in item.outputs if pin.enabled)

    birth = random_field("FLOAT", inputs["Seed"], None, inputs["Emission Seconds"], "Birth offset", -740, 420)
    elapsed = scalar("SUBTRACT", "Elapsed seconds", -740, 740, clock, inputs["Start Seconds"])
    age = scalar("SUBTRACT", "Particle age", -500, 620, elapsed, birth)
    seed = node("FunctionNodeIntegerMath", "Velocity seed", -740, -80)
    seed.operation = "ADD"
    link(inputs["Seed"], seed.inputs[0])
    seed.inputs[1].default_value = 1
    velocity = random_field(
        "FLOAT_VECTOR", seed.outputs[0], inputs["Velocity Min"], inputs["Velocity Max"], "Initial velocity", -500, -40
    )
    drift = scale(velocity, age, "Velocity displacement", -200, 320)
    squared = scalar("MULTIPLY", "Age squared", -200, 590, age, age)
    half = node("ShaderNodeMath", "Half age squared", 20, 590)
    half.operation = "MULTIPLY"
    link(squared, half.inputs[0])
    half.inputs[1].default_value = 0.5
    fall = scale(inputs["Acceleration"], half.outputs[0], "Acceleration displacement", 250, 580)
    position = node("ShaderNodeVectorMath", "Local position", 480, 420)
    position.operation = "ADD"
    link(drift, position.inputs[0])
    link(fall, position.inputs[1])
    mover = node("GeometryNodeSetPosition", "Particle sites", 720, 340)
    link(line.outputs["Mesh"], mover.inputs["Geometry"])
    link(position.outputs["Vector"], mover.inputs["Position"])

    born = node("FunctionNodeCompare", "Reached birth time", 20, 960)
    born.data_type = "FLOAT"
    born.operation = "GREATER_EQUAL"
    link(age, born.inputs[0])
    born.inputs[1].default_value = 0.0
    living = scalar("LESS_THAN", "Within lifetime", 250, 920, age, inputs["Lifetime Seconds"])
    visible = node("FunctionNodeBooleanMath", "Visible particles", 520, 880)
    visible.operation = "AND"
    link(born.outputs[0], visible.inputs[0])
    link(living, visible.inputs[1])
    rotation = scale(inputs["Angular Velocity"], age, "Spin in radians", 500, -120)
    particle = node("GeometryNodeInstanceOnPoints", "Particle instances", 960, 480)
    link(mover.outputs["Geometry"], particle.inputs["Points"])
    link(visible.outputs[0], particle.inputs["Selection"])
    link(inputs["Geometry"], particle.inputs["Instance"])
    link(rotation, particle.inputs["Rotation"])
    link(inputs["Scale"], particle.inputs["Scale"])
    output = node("NodeGroupOutput", "Effect geometry", 1200, 480)
    link(particle.outputs["Instances"], output.inputs["Geometry"])


def create_particle_burst_group(name):
    try:
        import bpy
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")

    if not isinstance(name, str) or not name.strip():
        return skill_error("Invalid group name", "Supply a non-empty node group name")
    if bpy.data.node_groups.get(name) is not None:
        return skill_error("Node group already exists", "Select a new group name")
    group = None
    try:
        group = bpy.data.node_groups.new(name, "GeometryNodeTree")
        build_group(group)
        sockets = {item.name: item.identifier for item in group.interface.items_tree if item.in_out == "INPUT"}
        return skill_success("Created particle burst geometry group", group_name=group.name, input_sockets=sockets)
    except Exception as exc:
        if group is not None:
            bpy.data.node_groups.remove(group)
        return skill_error("Could not create the particle graph on this host", str(exc))
