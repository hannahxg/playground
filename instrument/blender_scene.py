import bpy

scene = next((item for item in bpy.data.scenes if item.get("playground_arrangement")), None)
if scene is None:
    scene = bpy.data.scenes.new("Playground Arrangement")
    scene["playground_arrangement"] = True
old = next((item for item in scene.collection.children if item.get("playground_collage")), None)
collection = bpy.data.collections.new("Playground Collage")
collection["playground_collage"] = True
scene.collection.children.link(collection)


def clear(items):
    for obj in list(items.objects):
        mesh = obj.data
        materials = list(mesh.materials) if mesh is not None else []
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh is not None and not mesh.users:
            bpy.data.meshes.remove(mesh)
        for material in materials:
            if not material.users:
                bpy.data.materials.remove(material)
    bpy.data.collections.remove(items)


try:
    for index, track in enumerate(tracks):
        label = track["name"]
        if not track["texture"]:
            obj = bpy.data.objects.new(label, None)
            collection.objects.link(obj)
            obj.location = (index * 1.8, 0, 0)
            continue
        image = bpy.data.images.load(track["texture"], check_existing=True)
        material = bpy.data.materials.new(label)
        material.use_nodes = True
        nodes = material.node_tree.nodes
        texture = nodes.new("ShaderNodeTexImage")
        texture.image = image
        shader = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
        material.node_tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
        material.node_tree.links.new(texture.outputs["Alpha"], shader.inputs["Alpha"])
        mesh = bpy.data.meshes.new(label)
        mesh.from_pydata([(-.75,0,0),(.75,0,0),(.75,0,1.22),(-.75,0,1.22)], [], [(0,1,2,3)])
        uv = mesh.uv_layers.new()
        for loop, coordinate in zip(uv.data, [(0,0),(1,0),(1,1),(0,1)]):
            loop.uv = coordinate
        mesh.materials.append(material)
        steps = [-1] + track["steps"] if track["mode"] == "step" else [-1]
        for step in steps:
            obj = bpy.data.objects.new(label if step < 0 else f"{label} / {step + 1:02}", mesh)
            collection.objects.link(obj)
            obj.location = (index * 1.8 + max(0, step) * .13,
                            1.2 if track["mode"] == "loop" else max(0, step) * .18,
                            max(0, step) * .045)
            obj["sound_id"] = track["sound"]
except Exception:
    clear(collection)
    raise

if old is not None:
    clear(old)
if bpy.context.window is not None:
    bpy.context.window.scene = scene
print("PLAYGROUND_OK", len(collection.objects))

