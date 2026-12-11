import mset  # type: ignore
from typing import List, Optional, Tuple

from util.log import log


def get_all_materials():
    try:
        return mset.getAllMaterials()
    except Exception as e:
        log(f"getAllMaterials failed: {e}")
        return []


def get_all_material_names() -> List[str]:
    out: List[str] = []
    for m in get_all_materials():
        n = getattr(m, "name", "") or ""
        if n:
            out.append(n)
    return out


def get_selected_material():
    try:
        return mset.getSelectedMaterial()
    except Exception:
        return None


def get_selected_material_name() -> Optional[str]:
    m = get_selected_material()
    if not m:
        return None
    n = getattr(m, "name", "") or ""
    return n if n else None


def find_material_by_name(name: str):
    name_l = (name or "").strip().lower()
    if not name_l:
        return None
    for m in get_all_materials():
        n = getattr(m, "name", "") or ""
        if n.strip().lower() == name_l:
            return m
    return None


def get_or_create_material(name: str) -> Tuple[object, bool]:
    existing = find_material_by_name(name)
    if existing:
        return existing, False

    try:
        mat = mset.Material(name=name)
        return mat, True
    except Exception:
        pass

    try:
        mat = mset.Material(name)
        return mat, True
    except Exception as e:
        log(f"Failed to create material '{name}': {e}")
        return None, False


def _get_sub(material, block: str):
    try:
        return material.getSubroutine(block)
    except Exception:
        return None


def _set_subroutine(material, block: str, variant: str) -> bool:
    try:
        material.setSubroutine(block, variant)
        return True
    except Exception:
        return False


def _field_names(sub) -> List[str]:
    try:
        return list(sub.getFieldNames())
    except Exception:
        return []


def _has_field(sub, field: str) -> bool:
    return field in _field_names(sub)


def _set(sub, field: str, value) -> bool:
    try:
        sub.setField(field, value)
        return True
    except Exception:
        return False


def _set_srgb(sub, field: str, srgb: bool):
    try:
        f = sub.getField(field)
        if hasattr(f, "sRGB"):
            f.sRGB = bool(srgb)
    except Exception:
        pass


def _set_float_if_exists(sub, field: str, value: float):
    if _has_field(sub, field):
        _set(sub, field, float(value))


def _set_channel_if_exists(sub, channel: Optional[str]) -> None:
    """Set the 'Channel' dropdown if present. Tries string then int."""
    if not channel:
        return
    if not _has_field(sub, "Channel"):
        return

    ch = (channel or "").upper().strip()
    if ch not in ("R", "G", "B", "A"):
        return

    # Most builds accept a string like "R" / "G" / ...
    if _set(sub, "Channel", ch):
        return

    # Some builds may accept int enum 0..3
    mapping = {"R": 0, "G": 1, "B": 2, "A": 3}
    _set(sub, "Channel", mapping[ch])


# ------------------------------------------------------------
# Map assignment helpers
# Field names read from the Toolbag material UI
# Plus: force default scalar values to 1.0 when relevant
# ------------------------------------------------------------

def set_albedo(material, path: str, srgb: Optional[bool] = None) -> bool:
    _set_subroutine(material, "albedo", "Albedo")
    sub = _get_sub(material, "albedo")
    if not sub:
        log("No subroutine: albedo")
        return False
    if not _has_field(sub, "Albedo Map"):
        log("Field not found: albedo -> Albedo Map")
        return False
    ok = _set(sub, "Albedo Map", path)
    if ok:
        _set_srgb(sub, "Albedo Map", True if srgb is None else srgb)
    return ok


def set_normal(material, path: str, flip_green: bool, srgb: Optional[bool] = None) -> bool:
    sub = _get_sub(material, "surface")
    if not sub:
        log("No subroutine: surface")
        return False
    if not _has_field(sub, "Normal Map"):
        log("Field not found: surface -> Normal Map")
        return False

    ok = _set(sub, "Normal Map", path)
    if ok:
        _set_srgb(sub, "Normal Map", False if srgb is None else srgb)

    # Always set, so it can unflip too
    if _has_field(sub, "Flip Y"):
        _set(sub, "Flip Y", bool(flip_green))
    return ok


def set_microsurface_roughness(material, path: str, channel: Optional[str] = None,
                               srgb: Optional[bool] = None) -> bool:
    _set_subroutine(material, "microsurface", "Roughness")
    sub = _get_sub(material, "microsurface")
    if not sub:
        log("No subroutine: microsurface")
        return False
    if not _has_field(sub, "Roughness Map"):
        log("Field not found: microsurface -> Roughness Map")
        return False

    ok = _set(sub, "Roughness Map", path)
    if ok:
        _set_srgb(sub, "Roughness Map", False if srgb is None else srgb)
        _set_channel_if_exists(sub, channel)

    # Force scalar to 1.0 so the map drives it fully
    _set_float_if_exists(sub, "Roughness", 1.0)


    return ok


def set_microsurface_gloss(material, path: str, srgb: Optional[bool] = None) -> bool:
    _set_subroutine(material, "microsurface", "Gloss")
    sub = _get_sub(material, "microsurface")
    if not sub:
        log("No subroutine: microsurface")
        return False

    # Some Toolbag builds call it "Gloss Map", some might differ.
    if _has_field(sub, "Gloss Map"):
        ok = _set(sub, "Gloss Map", path)
        if ok:
            _set_srgb(sub, "Gloss Map", False if srgb is None else srgb)
    else:
        log("Field not found: microsurface -> Gloss Map")
        return False

    # Force scalar to 1.0 if field exists
    _set_float_if_exists(sub, "Gloss", 1.0)
    _set_float_if_exists(sub, "Glossiness", 1.0)

    return True


def set_reflectivity_metalness(material, path: str, channel: Optional[str] = None,
                               srgb: Optional[bool] = None) -> bool:
    _set_subroutine(material, "reflectivity", "Metalness")
    sub = _get_sub(material, "reflectivity")
    if not sub:
        log("No subroutine: reflectivity")
        return False
    if not _has_field(sub, "Metalness Map"):
        log("Field not found: reflectivity(Metalness) -> Metalness Map")
        return False

    ok = _set(sub, "Metalness Map", path)
    if ok:
        _set_srgb(sub, "Metalness Map", False if srgb is None else srgb)
        _set_channel_if_exists(sub, channel)

    # Force scalar to 1.0 so the map drives it fully
    _set_float_if_exists(sub, "Metalness", 1.0)


    return ok


# ------------------------------------------------------------
# Adv. Metalness
#
# Toolbag's Reflectivity dropdown has: None / Specular / Metalness /
# Adv. Metalness / Refractive Index.
# "Adv. Metalness" is the Metalness shader with an extra Specular
# (F0 / reflectance) map slot, which is exactly what we want when a
# texture set ships BOTH a metallic and a specular map.
#
# setSubroutine(subroutine, shader) takes the shader's UI name, so the
# name we need is "Adv. Metalness". Older/newer builds may spell it
# differently, so we try a few and verify by looking for the extra
# Specular Map field.
# ------------------------------------------------------------

ADV_METALNESS_SHADER_NAMES = (
    "Adv. Metalness",
    "Advanced Metalness",
    "Adv Metalness",
    "Metalness Advanced",
)

_ADV_SPEC_MAP_FIELDS = ("Specular Map", "Spec Map", "Specular Reflectivity Map")
_ADV_SPEC_SCALAR_FIELDS = ("Specular", "Intensity", "Specular Intensity")


def _find_field(sub, candidates) -> Optional[str]:
    """Case-insensitive lookup of the first field name that exists."""
    names = _field_names(sub)
    lowered = {n.strip().lower(): n for n in names}
    for c in candidates:
        hit = lowered.get(c.strip().lower())
        if hit:
            return hit
    return None


def _select_adv_metalness(material):
    """Switch Reflectivity to Adv. Metalness. Returns (sub, shader_name) or (None, None)."""
    for shader in ADV_METALNESS_SHADER_NAMES:
        if not _set_subroutine(material, "reflectivity", shader):
            continue
        sub = _get_sub(material, "reflectivity")
        if not sub:
            continue
        # Verify: it must have both the Metalness Map and the extra Specular Map
        if _find_field(sub, ("Metalness Map",)) and _find_field(sub, _ADV_SPEC_MAP_FIELDS):
            return sub, shader
    return None, None


def set_reflectivity_adv_metalness(
    material,
    metalness_path: str,
    specular_path: str,
    metalness_channel: Optional[str] = None,
    specular_channel: Optional[str] = None,
    metalness_srgb: Optional[bool] = None,
    specular_srgb: Optional[bool] = None,
) -> int:
    """
    Set Reflectivity -> Adv. Metalness and plug in whichever maps are given.
    Returns the number of maps that were actually linked (0..2).

    Either path may be empty. A specular map on its own still belongs here:
    Blender's "Specular IOR Level" is dielectric F0 inside a metalness model,
    which is exactly what Adv. Metalness implements. Toolbag's "Specular"
    reflectivity is the legacy spec/gloss workflow and means something else.

    Falls back to plain Metalness if this build has no Adv. Metalness shader.
    """
    sub, shader = _select_adv_metalness(material)

    if not sub:
        log("Adv. Metalness shader not available; falling back to Metalness (specular map skipped).")
        if not metalness_path:
            return 0
        return 1 if set_reflectivity_metalness(material, metalness_path, channel=metalness_channel,
                                              srgb=metalness_srgb) else 0

    linked = 0

    if metalness_path:
        metal_field = _find_field(sub, ("Metalness Map",))
        if metal_field and _set(sub, metal_field, metalness_path):
            _set_srgb(sub, metal_field, False if metalness_srgb is None else metalness_srgb)
            _set_channel_if_exists(sub, metalness_channel)
            linked += 1
        else:
            log(f"Field not found/failed: reflectivity({shader}) -> Metalness Map")

    spec_field = _find_field(sub, _ADV_SPEC_MAP_FIELDS) if specular_path else None
    if spec_field and _set(sub, spec_field, specular_path):
        _set_srgb(sub, spec_field, False if specular_srgb is None else specular_srgb)
        linked += 1

        # The specular slot may have its own channel picker in some builds.
        # Only touch it if it is a distinct field from the metalness Channel.
        spec_ch_field = _find_field(sub, ("Specular Channel", "Spec Channel"))
        if spec_ch_field and specular_channel:
            ch = (specular_channel or "").upper().strip()
            if ch in ("R", "G", "B", "A"):
                if not _set(sub, spec_ch_field, ch):
                    _set(sub, spec_ch_field, {"R": 0, "G": 1, "B": 2, "A": 3}[ch])
    elif specular_path:
        log(
            f"Field not found/failed: reflectivity({shader}) -> Specular Map. "
            f"Available fields: {_field_names(sub)}"
        )

    # Metalness is a 0..1 mask, so 1.0 means "let the map drive it fully" - but
    # ONLY when there is a map. With a specular map alone (cloth, skin, fabric)
    # forcing 1.0 would turn a dielectric into solid metal, so leave Toolbag's
    # default of 0 alone.
    if metalness_path:
        _set_float_if_exists(sub, "Metalness", 1.0)

    # The Specular field is NOT a mask - it is F0 itself. metalnessMap.frag
    # hardcodes vec3(0.04) for plain Metalness and, under METALNESS_ADVANCED,
    # replaces it with scaleAndBias(specularTexture). Toolbag's 0.04 default is
    # the standard 4% dielectric reflectance; forcing it to 1.0 would make every
    # dielectric a perfect mirror. Leave whatever the material already has.

    return linked


def set_reflectivity_specular(material, path: str, srgb: Optional[bool] = None) -> bool:
    _set_subroutine(material, "reflectivity", "Specular")
    sub = _get_sub(material, "reflectivity")
    if not sub:
        log("No subroutine: reflectivity")
        return False
    if not _has_field(sub, "Specular Map"):
        log("Field not found: reflectivity(Specular) -> Specular Map")
        return False

    ok = _set(sub, "Specular Map", path)
    if ok:
        _set_srgb(sub, "Specular Map", False if srgb is None else srgb)

    # Many spec workflows have an "Intensity" scalar here
    _set_float_if_exists(sub, "Intensity", 1.0)

    return ok


def set_emissive(material, path: str, srgb: Optional[bool] = None) -> bool:
    _set_subroutine(material, "emissive", "Emissive")
    sub = _get_sub(material, "emissive")
    if not sub:
        log("No subroutine: emissive")
        return False
    if not _has_field(sub, "Emissive Map"):
        log("Field not found: emissive -> Emissive Map")
        return False

    ok = _set(sub, "Emissive Map", path)
    if ok:
        _set_srgb(sub, "Emissive Map", True if srgb is None else srgb)

    # Force emissive intensity to 1.0
    _set_float_if_exists(sub, "Intensity", 1.0)

    return ok


def set_occlusion(material, path: str, channel: Optional[str] = None) -> bool:
    # Try without forcing a variant (Toolbag usually has this block)
    sub = _get_sub(material, "occlusion")
    if not sub:
        # Fallback names (some builds)
        sub = _get_sub(material, "occlusion")
    if not sub:
        log("No subroutine: occlusion")
        return False

    # Common field name
    field = None
    for cand in ("Occlusion Map", "AO Map", "Ambient Occlusion Map"):
        if _has_field(sub, cand):
            field = cand
            break

    if not field:
        log("Field not found: occlusion -> Occlusion Map")
        return False

    ok = _set(sub, field, path)
    if ok:
        _set_srgb(sub, field, False)
        _set_channel_if_exists(sub, channel)
    return ok


def set_alpha_map(material, path: str, threshold: float = 0.5, channel: Optional[str] = None) -> bool:
    _set_subroutine(material, "transparency", "Cutout")
    sub = _get_sub(material, "transparency")
    if not sub:
        log("No subroutine: transparency")
        return False

    if _has_field(sub, "Use Albedo Alpha"):
        _set(sub, "Use Albedo Alpha", False)

    if not _has_field(sub, "Alpha Map"):
        log("Field not found: transparency -> Alpha Map")
        return False

    ok = _set(sub, "Alpha Map", path)
    if ok:
        _set_srgb(sub, "Alpha Map", False)
        _set_channel_if_exists(sub, channel)
        if _has_field(sub, "Threshold"):
            _set(sub, "Threshold", float(threshold))

    # Alpha strength to 1.0 if present
    _set_float_if_exists(sub, "Alpha", 1.0)

    return ok


def enable_albedo_alpha_opacity(material, enabled: bool) -> bool:
    _set_subroutine(material, "transparency", "Cutout")
    sub = _get_sub(material, "transparency")
    if not sub:
        return False
    if not _has_field(sub, "Use Albedo Alpha"):
        return False

    ok = _set(sub, "Use Albedo Alpha", bool(enabled))
    if ok and enabled:
        # If using albedo alpha, make sure alpha strength is full if field exists
        _set_float_if_exists(sub, "Alpha", 1.0)
    return ok


def set_anisotropy_direction_map(material, path: str, srgb: Optional[bool] = None) -> bool:
    _set_subroutine(material, "reflection", "Anisotropic")
    sub = _get_sub(material, "reflection")
    if not sub:
        log("No subroutine: reflection")
        return False
    if not _has_field(sub, "Direction Map"):
        log("Field not found: reflection(Anisotropic) -> Direction Map")
        return False

    ok = _set(sub, "Direction Map", path)
    if ok:
        _set_srgb(sub, "Direction Map", False if srgb is None else srgb)

    # Anisotropy scalar to 1.0 if present
    _set_float_if_exists(sub, "Anisotropy", 1.0)

    return ok




# ------------------------------------------------------------
# Subsurface scattering
#
# Confirmed from the Toolbag material UI:
#   Transmission: [Subsurface Scattering]
#     Scatter Map / Scatter Depth (mm) / Fuzz Map / Fuzz
#     Mask Fuzz with Gloss / Use Translucency
#     Mask Map + Channel / Mask / Invert / Use Albedo Alpha
#
# Blender's SSS texture drives "Subsurface Weight", i.e. WHERE scattering
# applies - that is Toolbag's Mask Map, not Scatter Map (which is scatter
# colour). So the map goes to Mask Map.
#
# Caveat: setSubroutine's own error text lists only
#   subdivision, displacement, surface, microsurface, albedo, diffusion,
#   reflectivity, reflection, clearcoat *, occlusion, emissive, transparency,
#   texture
# and "transmission" is NOT in it, so this block may be unreachable from Python
# in this build. Everything below probes and reports honestly rather than
# pretending it worked.
# ------------------------------------------------------------

# Slot names to try with setSubroutine(). The shader lives in
# data/shader/mat/transmissivity/ (subsurfaceScatter.frag, refraction.frag,
# thinSurface.frag - matching the UI dropdown), while Python exposes it as the
# Material.transmission property. The two APIs use different names elsewhere
# too (property "emission" vs setSubroutine "emissive"), so try both spellings.
SUBSURFACE_SLOTS = ("transmissivity", "transmission", "subsurface")
SUBSURFACE_SHADERS = ("Subsurface Scattering", "Subsurface Scatter", "Subsurface")

# Where Blender's Subsurface Weight map belongs.
_SSS_MASK_FIELDS = ("Mask Map",)
# Any of these means we found the Subsurface Scattering subroutine.
_SSS_MARKER_FIELDS = ("Scatter Map", "Mask Map", "Fuzz Map", "Scatter Depth (mm)")


def _sub_name(sub) -> str:
    """MaterialSubroutine.name is readable (it just cannot be assigned)."""
    try:
        return getattr(sub, "name", "") or ""
    except Exception:
        return ""


def get_transmission_sub(material):
    """
    The Transmission slot's subroutine.

    Material.transmission is a documented property; getSubroutine() does not
    accept this slot in some builds, so the property comes first.
    """
    try:
        sub = getattr(material, "transmission", None)
        if sub is not None and hasattr(sub, "getFieldNames"):
            return sub
    except Exception:
        pass

    for slot in SUBSURFACE_SLOTS:
        sub = _get_sub(material, slot)
        if sub is not None and hasattr(sub, "getFieldNames"):
            return sub
    return None


def _borrow_sss_from_scene(material) -> bool:
    """
    Last resort: copy the subroutine off a material that is already on
    Subsurface Scattering. Material.transmission is assignable - the API
    complains 'The attribute value must be a MaterialSubroutine', which implies
    assignment is supported.
    """
    for other in get_all_materials():
        if other is material:
            continue
        sub = get_transmission_sub(other)
        if sub is None or not _find_field(sub, _SSS_MARKER_FIELDS):
            continue
        try:
            material.transmission = sub
        except Exception:
            continue
        new = get_transmission_sub(material)
        if new is not None and _find_field(new, _SSS_MARKER_FIELDS):
            log(f"Subsurface: copied the Transmission subroutine from '{getattr(other, 'name', '?')}'.")
            return True
    return False


def find_subsurface_subroutine(material):
    """
    Get the Transmission slot onto Subsurface Scattering.
    Returns (sub, how) or (None, None). Logs a full diagnosis on failure.
    """
    sub = get_transmission_sub(material)
    if sub is not None and _find_field(sub, _SSS_MARKER_FIELDS):
        return sub, f"already '{_sub_name(sub) or 'Subsurface Scattering'}'"

    tried = []
    for slot in SUBSURFACE_SLOTS:
        for shader in SUBSURFACE_SHADERS:
            ok = _set_subroutine(material, slot, shader)
            tried.append(f"{slot!r}/{shader!r}{'' if ok else ' (rejected)'}")
            if not ok:
                continue
            sub = get_transmission_sub(material)
            if sub is not None and _find_field(sub, _SSS_MARKER_FIELDS):
                return sub, f"setSubroutine({slot!r}, {shader!r})"

    if _borrow_sss_from_scene(material):
        sub = get_transmission_sub(material)
        if sub is not None and _find_field(sub, _SSS_MARKER_FIELDS):
            return sub, "copied from another material"

    # Diagnosis, so this is fixable from one log rather than guesswork.
    cur = get_transmission_sub(material)
    log("Subsurface: could not switch the Transmission slot to Subsurface Scattering.")
    log(f"  Transmission is currently: {_sub_name(cur) or '<unreadable>'}")
    log(f"  Its fields: {_field_names(cur) if cur is not None else '<no subroutine>'}")
    log(f"  Tried: {', '.join(tried)}")
    log("  Workaround: set one material's Transmission to Subsurface Scattering by "
        "hand, then re-run - the plugin can copy that subroutine to the others.")
    return None, None


def set_subsurface_mask(material, path: str, channel: Optional[str] = None,
                        srgb: Optional[bool] = None) -> bool:
    """Plug Blender's subsurface map into Transmission > Mask Map."""
    sub, how = find_subsurface_subroutine(material)
    if not sub:
        return False

    field = _find_field(sub, _SSS_MASK_FIELDS)
    if not field:
        log(f"Field not found: Transmission -> Mask Map. Available: {_field_names(sub)}")
        return False

    ok = _set(sub, field, path)
    if ok:
        _set_srgb(sub, field, False if srgb is None else srgb)
        _set_channel_if_exists(sub, channel)
        log(f"Subsurface -> Mask Map ({how})")
    else:
        log(f"Failed to set Transmission -> {field}")
    return ok
