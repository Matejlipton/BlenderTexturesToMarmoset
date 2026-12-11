"""
Export Blender material data as a sidecar JSON for the Marmoset Toolbag
"Textures to materials" plugin.

HOW TO USE
----------
1. Open your .blend and save it (the sidecar is written next to the .blend).
2. Scripting tab -> Open -> pick this file -> Run Script.
3. It writes  <yourfile>.marmoset.json  next to the .blend.
4. Export your FBX as usual.
5. In Toolbag: import the FBX, open the plugin, point it at the .json, Apply.

WHY THIS EXISTS
---------------
Marmoset's FBX importer has to guess how a material is set up, and it gets the
metallic+specular case wrong (it picks Specular Glossiness when the correct
answer is Adv. Metalness). Blender already knows the answer exactly, so we read
it here and hand it over instead of guessing from filenames on the other side.

Verified against Blender 5.0.1. Socket names are tried from a candidate list so
3.x / 4.x files also work.

Nothing is ever guessed: a slot driven by node maths this script cannot follow
is recorded under "unresolved" and reported, never approximated.
"""

import json
import os

try:
    import bpy  # type: ignore
except ImportError:  # allows the pure functions below to be unit tested
    bpy = None


SCHEMA_VERSION = 1

# Set to a path string to override where the JSON is written.
# None = write next to the .blend file.
OUTPUT_PATH = None

# Textures packed into the .blend (or whose original file is gone) are written
# out next to the sidecar so Toolbag can actually load them. The bytes are
# copied verbatim out of the .blend, so there is no re-encoding or quality loss.
# Set to False to leave them alone and only report the problem.
EXPORT_PACKED = True
PACKED_DIR_SUFFIX = "_textures"


# ----------------------------------------------------------------------
# Slot -> Principled BSDF socket candidates
#
# Confirmed against Blender 5.0.1. Older names kept as fallbacks:
#   3.x "Specular"   -> 4.x/5.x "Specular IOR Level"
#   3.x "Emission"   -> 4.x/5.x "Emission Color"
# ----------------------------------------------------------------------

SLOT_SOCKETS = {
    "albedo":      ["Base Color"],
    "metallic":    ["Metallic"],
    "specular":    ["Specular IOR Level", "Specular"],
    "roughness":   ["Roughness"],
    "normal":      ["Normal"],
    "emissive":    ["Emission Color", "Emission"],
    "opacity":     ["Alpha"],
    "anisotropic": ["Anisotropic Rotation", "Anisotropic"],
    # Subsurface: a texture on the weight socket is an SSS mask.
    "subsurface": ["Subsurface Weight", "Subsurface"],
}

# Scalar sockets worth recording when they are NOT linked (a constant is a fact,
# not a guess).
SCALAR_SOCKETS = {
    "metallic":         ["Metallic"],
    "roughness":        ["Roughness"],
    "specular":         ["Specular IOR Level", "Specular"],
    "ior":              ["IOR"],
    "alpha":            ["Alpha"],
    "emission_strength": ["Emission Strength"],
    "subsurface_weight": ["Subsurface Weight", "Subsurface"],
    "subsurface_scale":  ["Subsurface Scale"],
}

# Unlinked colour sockets. Recorded so the plugin can tell you what value to
# type into Toolbag when there is no texture for a slot.
COLOR_SOCKETS = {
    "albedo":   ["Base Color"],
    "emissive": ["Emission Color", "Emission"],
}

# Used to spot an SSS texture sitting in the node tree unconnected.
_SSS_HINTS = ("sss", "subsurface", "scatter", "translucen")

_CHANNEL_BY_SOCKET = {"Red": "R", "Green": "G", "Blue": "B", "Alpha": "A"}

# Colorspaces that are NOT sRGB-encoded. Everything else in Blender's OCIO
# config is a display/sRGB-ish space, so this list is the safer thing to
# enumerate. Confirmed against the 5.0.1 colorspace list.
_NON_COLOR_SPACES = {
    "Non-Color", "Raw", "Linear", "scene_linear",
    "Linear Rec.709", "Linear Rec.2020", "Linear CIE-XYZ D65",
    "Linear CIE-XYZ E", "Linear DCI-P3 D65", "Linear FilmLight E-Gamut",
    "ACES2065-1", "ACEScg", "ACEScc", "ACEScct",
    "AgX Log", "Filmic Log",
}

_MAX_DEPTH = 12


# ----------------------------------------------------------------------
# Pure traversal - no bpy access, so this is unit testable with fake nodes.
# Any object exposing .type / .inputs / .outputs / .image / .space works.
# ----------------------------------------------------------------------

def is_srgb(colorspace_name):
    return (colorspace_name or "") not in _NON_COLOR_SPACES


def _socket_input(node, name):
    try:
        return node.inputs[name]
    except (KeyError, TypeError, IndexError):
        return None


def resolve_socket(socket, _depth=0):
    """
    Follow a socket back to the image that drives it.

    Returns (result, unresolved). Exactly one is not None.

    result is a dict:
        image      the image datablock (caller turns it into a path)
        channel    "R"/"G"/"B"/"A" if a Separate Color node selected one
        from_alpha True if it came off the image's Alpha output
        invert     True if an Invert node sits in the chain
        strength   Normal Map strength, when one was crossed
        space      Normal Map space, when one was crossed
    """
    if socket is None:
        return None, {"reason": "no such socket"}

    if not getattr(socket, "is_linked", False):
        return None, None  # not linked is not an error, just nothing to do

    if _depth > _MAX_DEPTH:
        return None, {"reason": "node chain too deep"}

    try:
        link = socket.links[0]
    except (IndexError, AttributeError):
        return None, {"reason": "no link"}

    node = link.from_node
    ntype = getattr(node, "type", "")

    if ntype == "TEX_IMAGE":
        if getattr(node, "image", None) is None:
            return None, {"reason": "image node has no image", "node": ntype}
        return {
            "image": node.image,
            "from_alpha": getattr(link.from_socket, "name", "") == "Alpha",
        }, None

    if ntype in ("SEPARATE_COLOR", "SEPRGB"):
        channel = _CHANNEL_BY_SOCKET.get(getattr(link.from_socket, "name", ""))
        inner, unresolved = resolve_socket(_socket_input(node, "Color"), _depth + 1)
        if inner is None:
            return None, unresolved or {"reason": "separate color has no image", "node": ntype}
        inner["channel"] = channel
        return inner, None

    if ntype == "NORMAL_MAP":
        space = getattr(node, "space", "TANGENT")
        if space != "TANGENT":
            return None, {"reason": f"normal map space is {space}, only TANGENT supported",
                          "node": ntype}
        inner, unresolved = resolve_socket(_socket_input(node, "Color"), _depth + 1)
        if inner is None:
            return None, unresolved or {"reason": "normal map has no image", "node": ntype}
        strength = _socket_input(node, "Strength")
        inner["strength"] = float(getattr(strength, "default_value", 1.0)) if strength else 1.0
        inner["space"] = space
        return inner, None

    if ntype == "INVERT":
        inner, unresolved = resolve_socket(_socket_input(node, "Color"), _depth + 1)
        if inner is None:
            return None, unresolved or {"reason": "invert has no image", "node": ntype}
        inner["invert"] = True
        return inner, None

    # MIX / MATH / COLORRAMP / GROUP / anything else: do not guess.
    return None, {"reason": "unsupported node in chain", "node": ntype}


# ----------------------------------------------------------------------
# bpy-dependent collection
# ----------------------------------------------------------------------

_PACKED_CACHE = {}
_PACKED_NAMES = {}


def _safe_basename(image):
    """Prefer the original filename; fall back to the datablock name."""
    raw = getattr(image, "filepath", "") or ""
    name = os.path.basename(raw.replace("\\", "/")) if raw else ""
    if not name:
        name = image.name
    if not os.path.splitext(name)[1]:
        name += ".png"
    return name


def _write_packed(image, out_dir):
    """
    Copy a packed image's bytes straight out of the .blend. Verbatim, so a JPG
    stays byte-identical rather than being re-encoded.
    Returns the written path, or "" if it could not be written.
    """
    key = image.name
    if key in _PACKED_CACHE:
        return _PACKED_CACHE[key]

    pf = getattr(image, "packed_file", None)
    data = getattr(pf, "data", None) if pf else None

    name = _safe_basename(image)
    # Two different datablocks can share a basename; keep them apart.
    owner = _PACKED_NAMES.get(name.lower())
    if owner is not None and owner != key:
        stem, ext = os.path.splitext(name)
        name = f"{stem}__{image.name.replace('.', '_')}{ext}"
    _PACKED_NAMES.setdefault(name.lower(), key)

    target = os.path.join(out_dir, name)

    try:
        os.makedirs(out_dir, exist_ok=True)
        if data:
            with open(target, "wb") as f:
                f.write(data)
        else:
            # Not packed but missing (or generated): re-encode via Blender.
            saved = image.filepath_raw
            try:
                image.filepath_raw = target
                image.save()
            finally:
                image.filepath_raw = saved
    except Exception as e:
        print(f"[marmoset-sidecar] could not write '{image.name}': {e}")
        _PACKED_CACHE[key] = ""
        return ""

    _PACKED_CACHE[key] = target
    return target


def _image_paths(image, json_dir):
    """Absolute path plus a path relative to the sidecar, and any warning."""
    warning = None

    raw = getattr(image, "filepath", "") or ""
    try:
        abs_path = bpy.path.abspath(raw, library=getattr(image, "library", None))
    except Exception:
        abs_path = raw
    abs_path = os.path.normpath(abs_path) if abs_path else ""

    is_packed = bool(getattr(image, "packed_file", None))
    on_disk = bool(abs_path) and os.path.isfile(abs_path)

    if (is_packed or not on_disk) and getattr(image, "source", "") != "TILED":
        if EXPORT_PACKED and json_dir:
            blend_stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0] or "blend"
            out_dir = os.path.join(json_dir, blend_stem + PACKED_DIR_SUFFIX)
            written = _write_packed(image, out_dir)
            if written:
                abs_path = os.path.normpath(written)
                on_disk = True
            else:
                warning = "packed image could not be written out"
        elif is_packed:
            warning = "image is packed into the .blend - unpack it or Toolbag cannot load it"

    rel_path = ""
    if abs_path and json_dir:
        try:
            rel_path = os.path.relpath(abs_path, json_dir).replace("\\", "/")
        except ValueError:
            rel_path = ""  # different drive

    if abs_path and not on_disk and not os.path.isfile(abs_path) and not warning:
        warning = "file not found on disk"

    if getattr(image, "source", "") == "TILED":
        warning = (warning + "; " if warning else "") + "UDIM tiled image"

    return abs_path, rel_path, warning


def _slot_entry(result, image, json_dir):
    abs_path, rel_path, warning = _image_paths(image, json_dir)

    entry = {
        "path_abs": abs_path,
        "path_rel": rel_path,
        "srgb": is_srgb(getattr(image.colorspace_settings, "name", "")),
    }
    if result.get("channel"):
        entry["channel"] = result["channel"]
    if result.get("invert"):
        entry["invert"] = True
    if "strength" in result:
        entry["strength"] = result["strength"]
    if warning:
        entry["warning"] = warning
    return entry


def _find_principled(node_tree):
    if node_tree is None:
        return None
    output = None
    for n in node_tree.nodes:
        if n.type == "OUTPUT_MATERIAL" and getattr(n, "is_active_output", False):
            output = n
            break
    if output is not None:
        surf = _socket_input(output, "Surface")
        if surf is not None and getattr(surf, "is_linked", False):
            node = surf.links[0].from_node
            if node.type == "BSDF_PRINCIPLED":
                return node
    for n in node_tree.nodes:
        if n.type == "BSDF_PRINCIPLED":
            return n
    return None


def _first_socket(node, names):
    for name in names:
        s = _socket_input(node, name)
        if s is not None:
            return s, name
    return None, None


def collect_material(mat, json_dir):
    data = {
        "workflow": "metalness",
        "slots": {},
        "scalars": {},
        "use_albedo_alpha": False,
        "unresolved": [],
        "extra_images": [],
        "colors": {},
        "sss_candidates": [],
    }

    if not getattr(mat, "use_nodes", False) or mat.node_tree is None:
        data["unresolved"].append({"slot": "*", "reason": "material does not use nodes"})
        return data

    bsdf = _find_principled(mat.node_tree)
    if bsdf is None:
        data["unresolved"].append({"slot": "*", "reason": "no Principled BSDF found"})
        return data

    used_images = set()
    results = {}

    for slot, candidates in SLOT_SOCKETS.items():
        socket, socket_name = _first_socket(bsdf, candidates)
        if socket is None:
            continue

        result, unresolved = resolve_socket(socket)
        if unresolved:
            entry = {"slot": slot, "socket": socket_name}
            entry.update(unresolved)
            data["unresolved"].append(entry)
            continue
        if result is None:
            continue

        results[slot] = result
        data["slots"][slot] = _slot_entry(result, result["image"], json_dir)
        used_images.add(result["image"].name)

    # Opacity coming off the albedo image's own Alpha output is Marmoset's
    # "Use Albedo Alpha", not a separate alpha map.
    op, al = results.get("opacity"), results.get("albedo")
    if op and al and op.get("from_alpha") and op["image"] is al["image"]:
        data["use_albedo_alpha"] = True
        data["slots"].pop("opacity", None)

    # Marmoset defaults to OpenGL (+Y) normals, and so does Blender, so a
    # Blender-sourced tangent normal needs no green-channel flip.
    if "normal" in data["slots"]:
        data["slots"]["normal"]["flip_green"] = False

    # Workflow: the entire point of this bridge.
    #
    # Any specular map means Adv. Metalness, with or without a metallic map.
    # Principled BSDF has no spec/gloss workflow - "Specular IOR Level" is the
    # dielectric F0 term inside a metalness model, and Adv. Metalness is
    # Toolbag's exact counterpart. Toolbag's plain "Specular" reflectivity is
    # the legacy spec/gloss workflow and would misread the map, so this
    # exporter never emits it.
    has_s = "specular" in data["slots"]
    data["workflow"] = "adv_metalness" if has_s else "metalness"

    # Unlinked colour sockets, so the plugin can report what to type by hand.
    for key, candidates in COLOR_SOCKETS.items():
        socket, _ = _first_socket(bsdf, candidates)
        if socket is None or getattr(socket, "is_linked", False):
            continue
        val = getattr(socket, "default_value", None)
        try:
            data["colors"][key] = [round(float(c), 4) for c in list(val)[:3]]
        except Exception:
            pass

    # Constant values on unlinked sockets are facts, so record them.
    for key, candidates in SCALAR_SOCKETS.items():
        socket, _ = _first_socket(bsdf, candidates)
        if socket is None or getattr(socket, "is_linked", False):
            continue
        val = getattr(socket, "default_value", None)
        if isinstance(val, (int, float)):
            data["scalars"][key] = round(float(val), 4)

    # Every image in the material we did not consume. Principled has no AO
    # input, so occlusion usually shows up here rather than in a slot.
    for n in mat.node_tree.nodes:
        if n.type != "TEX_IMAGE" or getattr(n, "image", None) is None:
            continue
        if n.image.name in used_images:
            continue
        abs_path, rel_path, warning = _image_paths(n.image, json_dir)
        extra = {
            "label": n.label or n.name,
            "image": n.image.name,
            "path_abs": abs_path,
            "path_rel": rel_path,
            "srgb": is_srgb(getattr(n.image.colorspace_settings, "name", "")),
        }
        if warning:
            extra["warning"] = warning
        data["extra_images"].append(extra)

        # An SSS texture is often left unconnected in Blender while Subsurface
        # Weight is dialled in as a constant. Flag it as a candidate - it is
        # NOT promoted to a slot here, the Toolbag side decides.
        hay = f"{n.label} {n.name} {n.image.name} {rel_path}".lower()
        if any(h in hay for h in _SSS_HINTS):
            data["sss_candidates"].append(dict(extra))

    return data


def build_document(json_dir):
    materials = {}
    for mat in bpy.data.materials:
        if getattr(mat, "is_grease_pencil", False):
            continue
        if mat.users == 0:
            continue
        materials[mat.name] = collect_material(mat, json_dir)

    objects = {}
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        names = [s.material.name for s in obj.material_slots if s.material]
        if names:
            objects[obj.name] = names

    return {
        "version": SCHEMA_VERSION,
        "generator": f"blender {bpy.app.version_string}",
        "blend_file": bpy.data.filepath,
        "materials": materials,
        "objects": objects,
    }


def resolve_output_path():
    if OUTPUT_PATH:
        return os.path.normpath(OUTPUT_PATH)
    blend = bpy.data.filepath
    if not blend:
        raise RuntimeError(
            "Save the .blend first - the sidecar is written next to it "
            "(or set OUTPUT_PATH at the top of this script)."
        )
    base = os.path.splitext(blend)[0]
    return base + ".marmoset.json"


def main():
    out_path = resolve_output_path()
    json_dir = os.path.dirname(out_path)

    doc = build_document(json_dir)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)

    n_mats = len(doc["materials"])
    n_slots = sum(len(m["slots"]) for m in doc["materials"].values())
    n_unres = sum(len(m["unresolved"]) for m in doc["materials"].values())
    n_adv = sum(1 for m in doc["materials"].values() if m["workflow"] == "adv_metalness")

    print(f"[marmoset-sidecar] wrote {out_path}")
    print(f"[marmoset-sidecar] {n_mats} materials, {n_slots} texture slots, "
          f"{n_adv} using Adv. Metalness, {n_unres} unresolved")

    for name, m in sorted(doc["materials"].items()):
        if m["unresolved"]:
            for u in m["unresolved"]:
                print(f"[marmoset-sidecar]   UNRESOLVED {name}.{u.get('slot')}: "
                      f"{u.get('reason')} ({u.get('node', '-')})")
        for slot, entry in sorted(m["slots"].items()):
            if entry.get("warning"):
                print(f"[marmoset-sidecar]   WARNING {name}.{slot}: {entry['warning']}")

    return out_path


if __name__ == "__main__":
    main()
