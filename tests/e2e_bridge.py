"""End-to-end: real Blender-generated sidecar -> stubbed Toolbag -> assert materials."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))   # repo root = the plugin package

import stub_mset
stub_mset.install()

from ui.window import TexturesToMaterialsWindow, PLUGIN_TITLE

JSON = os.path.join(HERE, "fixture.marmoset.json")

ok = []
def chk(label, cond, extra=""):
    ok.append(cond)
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f"  <- {extra}" if not cond and extra else ""))

def fields(mat):
    """{(block, shader, field): value}"""
    out = {}
    for block, sub in mat.subs.items():
        for k, v in sub.values.items():
            out[(block, sub.shader, k)] = v
    return out

def get(mat, block, field):
    for (b, sh, f), v in fields(mat).items():
        if b == block and f == field:
            return sh, v
    return None, None


# Scene materials named exactly as in Blender, plus one deliberately mangled
# to exercise the name join.
stub_mset.reset_scene(["AdvMetal", "MetalOnly", "SpecOnly", "packed orm",
                       "AlbedoAlpha", "InvertRough", "Unresolvable", "ObjSpaceNormal"])

w = TexturesToMaterialsWindow()
w.json_field.value = JSON

print(PLUGIN_TITLE)
print("\n-- preview --")
w._on_preview()
print("STATUS :", w.status.text)
print("STATUS2:", w.status2.text)

print("\n-- apply --")
w._on_apply()
print("STATUS :", w.status.text)

by_name = {m.name: m for m in stub_mset.getAllMaterials()}

print("\n=== 1. THE BUG: Adv. Metalness with BOTH slots ===")
m = by_name["AdvMetal"]
sh, v = get(m, "reflectivity", "Metalness Map")
chk("reflectivity shader is Adv. Metalness", sh == "Adv. Metalness", sh)
chk("Metalness Map set", bool(v), v)
sh2, v2 = get(m, "reflectivity", "Specular Map")
chk("Specular Map set on same subroutine", sh2 == "Adv. Metalness" and bool(v2), (sh2, v2))
chk("metalness file correct", str(v).endswith("adv_metallic.png"), v)
chk("specular file correct", str(v2).endswith("adv_specular.png"), v2)

print("\n=== 2. sRGB from Blender, per texture ===")
alb = m.subs["albedo"].getField("Albedo Map")
nrm = m.subs["surface"].getField("Normal Map")
met = m.subs["reflectivity"].getField("Metalness Map")
chk("albedo sRGB True", alb.sRGB is True)
chk("normal sRGB False", nrm.sRGB is False)
chk("metalness sRGB False", met.sRGB is False)

print("\n=== 3. normal flip off (Blender and Marmoset both OpenGL) ===")
_, flip = get(m, "surface", "Flip Y")
chk("Flip Y is False", flip is False, flip)

print("\n=== 4. single-map workflows ===")
sh, _ = get(by_name["MetalOnly"], "reflectivity", "Metalness Map")
chk("MetalOnly -> plain Metalness", sh == "Metalness", sh)
# A Blender specular map is dielectric F0 in a metalness model, so it belongs
# on Adv. Metalness even with no metallic map. Toolbag's legacy "Specular"
# reflectivity means something else and must never be used here.
sh, v = get(by_name["SpecOnly"], "reflectivity", "Specular Map")
chk("SpecOnly -> Adv. Metalness (not legacy Specular)", sh == "Adv. Metalness" and bool(v), sh)
chk("SpecOnly has no metalness map", get(by_name["SpecOnly"], "reflectivity", "Metalness Map")[1] is None)
bad = [m.name for m in stub_mset.getAllMaterials()
       if m.subs.get("reflectivity") and m.subs["reflectivity"].shader == "Specular"]
chk("nothing on legacy Specular shader", not bad, bad)

print("=== 4b. scalars driven to 1.0 so maps are not scaled down ===")
adv = by_name["AdvMetal"].subs["reflectivity"].values
chk("adv Metalness scalar 1.0", adv.get("Metalness") == 1.0, adv.get("Metalness"))
# Specular is F0, not a mask - Toolbag's 0.04 dielectric default must survive
chk("adv Specular scalar left alone", "Specular" not in adv, adv.get("Specular"))
chk("roughness scalar 1.0",
    by_name["InvertRough"].subs["microsurface"].values.get("Roughness") == 1.0,
    by_name["InvertRough"].subs["microsurface"].values)
chk("SpecOnly Specular scalar left alone",
    "Specular" not in by_name["SpecOnly"].subs["reflectivity"].values,
    by_name["SpecOnly"].subs["reflectivity"].values.get("Specular"))
# No metalness map -> Metalness must stay at Toolbag's 0, or cloth becomes metal
chk("SpecOnly Metalness scalar NOT forced",
    "Metalness" not in by_name["SpecOnly"].subs["reflectivity"].values,
    by_name["SpecOnly"].subs["reflectivity"].values.get("Metalness"))

print("\n=== 5. packed ORM channels + mangled material name join ===")
m = by_name["packed orm"]   # sidecar says "PackedORM"
chk("matched 'PackedORM' -> 'packed orm'", bool(m.subs), "no maps applied")
_, rch = get(m, "microsurface", "Channel")
_, mch = get(m, "reflectivity", "Channel")
chk("roughness channel G", rch == "G", rch)
chk("metallic channel B", mch == "B", mch)

print("\n=== 6. albedo alpha ===")
m = by_name["AlbedoAlpha"]
_, ua = get(m, "transparency", "Use Albedo Alpha")
chk("Use Albedo Alpha True", ua is True, ua)
chk("no Alpha Map", get(m, "transparency", "Alpha Map")[1] is None)
_, ua2 = get(by_name["AdvMetal"], "transparency", "Use Albedo Alpha")
chk("AdvMetal did NOT get albedo alpha", ua2 is not True, ua2)

print("\n=== 7. unresolved slots never applied ===")
chk("Unresolvable has no roughness", get(by_name["Unresolvable"], "microsurface", "Roughness Map")[1] is None)
chk("ObjSpaceNormal has no normal", get(by_name["ObjSpaceNormal"], "surface", "Normal Map")[1] is None)
chk("status flags attention", "unresolved" in (w.status2.text or "").lower(), w.status2.text)

print(f"\n{sum(ok)}/{len(ok)} passed")
raise SystemExit(0 if all(ok) else 1)
