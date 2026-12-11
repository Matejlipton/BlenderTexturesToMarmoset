"""Build a fixture .blend covering every case the sidecar exporter must handle.
Run headless:  blender --background --factory-startup --python make_fixture.py
"""
import bpy, os, sys

HERE = os.path.dirname(os.path.abspath(bpy.data.filepath or __file__))
if "--" in sys.argv:
    HERE = sys.argv[sys.argv.index("--") + 1]

TEX = os.path.join(HERE, "fixtex")
os.makedirs(TEX, exist_ok=True)


def tex_file(name):
    """A real file on disk so path resolution is exercised for real."""
    p = os.path.join(TEX, name)
    if not os.path.isfile(p):
        img = bpy.data.images.new("_tmp", 4, 4)
        img.filepath_raw = p
        img.file_format = "PNG"
        img.save()
        bpy.data.images.remove(img)
    return p


def load(name, colorspace):
    img = bpy.data.images.load(tex_file(name), check_existing=True)
    img.colorspace_settings.name = colorspace
    return img


def new_mat(name):
    for m in list(bpy.data.materials):
        if m.name == name:
            bpy.data.materials.remove(m)
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    return m, m.node_tree, m.node_tree.nodes["Principled BSDF"]


def img_node(nt, image, x=-600, y=0):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = image
    n.location = (x, y)
    return n


# reset scene
bpy.ops.wm.read_factory_settings(use_empty=True)

# ---------------------------------------------------------------- 1. adv metalness
m, nt, b = new_mat("AdvMetal")
nt.links.new(img_node(nt, load("adv_color.png", "sRGB"), y=400).outputs["Color"],
             b.inputs["Base Color"])
nt.links.new(img_node(nt, load("adv_metallic.png", "Non-Color"), y=200).outputs["Color"],
             b.inputs["Metallic"])
nt.links.new(img_node(nt, load("adv_specular.png", "Non-Color"), y=0).outputs["Color"],
             b.inputs["Specular IOR Level"])
nm = nt.nodes.new("ShaderNodeNormalMap")
nm.inputs["Strength"].default_value = 0.8
nt.links.new(img_node(nt, load("adv_normal.png", "Non-Color"), y=-200).outputs["Color"],
             nm.inputs["Color"])
nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])

# ---------------------------------------------------------------- 2. metalness only
m, nt, b = new_mat("MetalOnly")
nt.links.new(img_node(nt, load("mo_color.png", "sRGB")).outputs["Color"], b.inputs["Base Color"])
nt.links.new(img_node(nt, load("mo_metallic.png", "Non-Color"), y=200).outputs["Color"],
             b.inputs["Metallic"])

# ---------------------------------------------------------------- 3. specular only
m, nt, b = new_mat("SpecOnly")
nt.links.new(img_node(nt, load("so_spec.png", "Non-Color")).outputs["Color"],
             b.inputs["Specular IOR Level"])

# ---------------------------------------------------------------- 4. packed ORM via Separate Color
m, nt, b = new_mat("PackedORM")
orm = img_node(nt, load("orm.png", "Non-Color"))
sep = nt.nodes.new("ShaderNodeSeparateColor")
nt.links.new(orm.outputs["Color"], sep.inputs["Color"])
nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])   # G = roughness
nt.links.new(sep.outputs["Blue"], b.inputs["Metallic"])     # B = metallic

# ---------------------------------------------------------------- 5. albedo alpha opacity
m, nt, b = new_mat("AlbedoAlpha")
a = img_node(nt, load("aa_color.png", "sRGB"))
nt.links.new(a.outputs["Color"], b.inputs["Base Color"])
nt.links.new(a.outputs["Alpha"], b.inputs["Alpha"])

# ---------------------------------------------------------------- 6. unresolved + extra image
m, nt, b = new_mat("Unresolvable")
mix = nt.nodes.new("ShaderNodeMix")
mix.data_type = "RGBA"
nt.links.new(img_node(nt, load("u_a.png", "Non-Color")).outputs["Color"], mix.inputs[6])
nt.links.new(mix.outputs[2], b.inputs["Roughness"])
img_node(nt, load("u_ao.png", "Non-Color"), y=-400).label = "AO"   # unconnected -> extra_images

# ---------------------------------------------------------------- 7. inverted roughness
m, nt, b = new_mat("InvertRough")
inv = nt.nodes.new("ShaderNodeInvert")
nt.links.new(img_node(nt, load("ir_gloss.png", "Non-Color")).outputs["Color"], inv.inputs["Color"])
nt.links.new(inv.outputs["Color"], b.inputs["Roughness"])

# ---------------------------------------------------------------- 8. object-space normal (must be unresolved)
m, nt, b = new_mat("ObjSpaceNormal")
nm = nt.nodes.new("ShaderNodeNormalMap")
nm.space = "OBJECT"
nt.links.new(img_node(nt, load("os_normal.png", "Non-Color")).outputs["Color"], nm.inputs["Color"])
nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])

# ------------------------------------------------- 9. SSS texture wired to Subsurface Weight
m, nt, b = new_mat("SSSWired")
nt.links.new(img_node(nt, load("sw_color.png", "sRGB"), y=200).outputs["Color"], b.inputs["Base Color"])
nt.links.new(img_node(nt, load("sw_sss.png", "Non-Color")).outputs["Color"],
             b.inputs["Subsurface Weight"])

# ---------------------------------- 10. SSS texture UNCONNECTED but weight = 1.0 (the real case)
m, nt, b = new_mat("SSSLoose")
nt.links.new(img_node(nt, load("sl_color.png", "sRGB"), y=200).outputs["Color"], b.inputs["Base Color"])
b.inputs["Subsurface Weight"].default_value = 1.0
img_node(nt, load("Head_SSS.png", "Non-Color"), y=-300)      # never linked

# ---------------------------------- 11. loose SSS but weight = 0 -> must NOT be promoted
m, nt, b = new_mat("SSSWeightZero")
nt.links.new(img_node(nt, load("sz_color.png", "sRGB"), y=200).outputs["Color"], b.inputs["Base Color"])
b.inputs["Subsurface Weight"].default_value = 0.0
img_node(nt, load("sz_sss.png", "Non-Color"), y=-300)

# ---------------------------------- 12. two loose SSS textures -> ambiguous, must not guess
m, nt, b = new_mat("SSSAmbiguous")
b.inputs["Subsurface Weight"].default_value = 1.0
img_node(nt, load("amb_sss_a.png", "Non-Color"), y=-300)
img_node(nt, load("amb_subsurface_b.png", "Non-Color"), y=-500)

# ---------------------------------- 13. no albedo, no roughness map -> must report constants
m, nt, b = new_mat("ConstantsOnly")
b.inputs["Base Color"].default_value = (0.8, 0.2, 0.1, 1.0)
b.inputs["Roughness"].default_value = 0.35
nt.links.new(img_node(nt, load("co_normal.png", "Non-Color")).outputs["Color"],
             nt.nodes.new("ShaderNodeNormalMap").inputs["Color"])

# give every material a user so build_document keeps it
for i, mat in enumerate(bpy.data.materials):
    mesh = bpy.data.meshes.new(f"mesh_{mat.name}")
    obj = bpy.data.objects.new(f"obj_{mat.name}", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)

out = os.path.join(HERE, "fixture.blend")
bpy.ops.wm.save_as_mainfile(filepath=out)
print("FIXTURE_SAVED", out)
