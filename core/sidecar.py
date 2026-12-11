"""
Reader for the .marmoset.json sidecar written by
blender/export_marmoset_sidecar.py.

No `mset` import, so this can be exercised headlessly outside Toolbag.
"""

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from util.log import log

SCHEMA_VERSION = 1

IMAGE_EXTS = {".png", ".tga", ".tif", ".tiff", ".jpg", ".jpeg", ".bmp", ".exr", ".dds", ".psd"}

# Conventional colour space per slot. Used only to warn when the sidecar
# disagrees, which usually means the Blender file has a texture on the wrong
# colour space. The sidecar value always wins - the point of the bridge is to
# match what Blender actually shows.
_CONVENTIONAL_SRGB = {
    "albedo": True,
    "emissive": True,
    "normal": False,
    "roughness": False,
    "glossiness": False,
    "metallic": False,
    "specular": False,
    "opacity": False,
    "occlusion": False,
    "anisotropic": False,
    "subsurface": False,
}


@dataclass
class SlotRef:
    slot: str
    path: str = ""
    srgb: bool = False
    channel: Optional[str] = None
    invert: bool = False
    strength: float = 1.0
    flip_green: bool = False
    warning: str = ""
    exists: bool = True


@dataclass
class MaterialSpec:
    name: str
    workflow: str = "metalness"
    slots: Dict[str, SlotRef] = field(default_factory=dict)
    scalars: Dict[str, float] = field(default_factory=dict)
    use_albedo_alpha: bool = False
    unresolved: List[dict] = field(default_factory=list)
    extra_images: List[dict] = field(default_factory=list)
    colors: Dict[str, List[float]] = field(default_factory=dict)
    sss_candidates: List[dict] = field(default_factory=list)

    def blender_hint(self, slot: str) -> str:
        """What to type into Toolbag when this slot has no texture."""
        if slot in self.colors:
            r, g, b = (self.colors[slot] + [0, 0, 0])[:3]
            return f"Blender colour {r:.2f},{g:.2f},{b:.2f}"
        if slot in self.scalars:
            return f"Blender value {self.scalars[slot]:.3g}"
        return ""


@dataclass
class Sidecar:
    path: str
    version: int
    generator: str
    blend_file: str
    materials: Dict[str, MaterialSpec] = field(default_factory=dict)
    objects: Dict[str, List[str]] = field(default_factory=dict)

    def missing_files(self):
        """[(material, slot, path)] for every texture that is not on disk."""
        out = []
        for name, spec in self.materials.items():
            for slot, ref in spec.slots.items():
                if not ref.exists:
                    out.append((name, slot, ref.path))
        return out

    def sss_findings(self):
        """
        [(material, description)] for anything that looks like subsurface work
        in Blender. Nothing is applied - Toolbag's Transmission slot is left
        alone and this is purely a heads-up.
        """
        out = []
        for name, spec in sorted(self.materials.items()):
            weight = float(spec.scalars.get("subsurface_weight", 0.0) or 0.0)
            tex = []
            if "subsurface" in spec.slots:
                tex.append(os.path.basename(spec.slots["subsurface"].path))
            seen = {t.lower() for t in tex}
            for cand in spec.sss_candidates:
                base = os.path.basename(
                    (cand.get("path_abs") or cand.get("path_rel") or "").replace("\\", "/"))
                if base and base.lower() not in seen:
                    seen.add(base.lower())
                    tex.append(base)

            if not tex and weight <= 0.0:
                continue

            bits = []
            if weight > 0.0:
                bits.append(f"weight {weight:g}")
            bits.append(", ".join(tex) if tex else "no texture")
            out.append((name, "; ".join(bits)))
        return out

    def unresolved(self):
        """[(material, slot, reason)] for everything Blender could not resolve."""
        out = []
        for name, spec in self.materials.items():
            for u in spec.unresolved:
                node = u.get("node")
                reason = u.get("reason", "unresolved")
                out.append((name, u.get("slot", "?"), f"{reason}" + (f" ({node})" if node else "")))
        return out


def _resolve_path(entry: dict, json_dir: str) -> str:
    """
    Relative first so a moved or shared pair still resolves, absolute as
    fallback. Returns whichever exists, else the best guess for reporting.
    """
    rel = (entry.get("path_rel") or "").strip()
    ab = (entry.get("path_abs") or "").strip()

    if rel:
        cand = os.path.normpath(os.path.join(json_dir, rel))
        if os.path.isfile(cand):
            return cand
    if ab and os.path.isfile(ab):
        return os.path.normpath(ab)

    if ab:
        return os.path.normpath(ab)
    if rel:
        return os.path.normpath(os.path.join(json_dir, rel))
    return ""


def _slot_from_entry(slot: str, entry: dict, json_dir: str) -> SlotRef:
    path = _resolve_path(entry, json_dir)
    ref = SlotRef(
        slot=slot,
        path=path,
        srgb=bool(entry.get("srgb", _CONVENTIONAL_SRGB.get(slot, False))),
        channel=entry.get("channel"),
        invert=bool(entry.get("invert", False)),
        strength=float(entry.get("strength", 1.0)),
        flip_green=bool(entry.get("flip_green", False)),
        warning=entry.get("warning", "") or "",
        exists=bool(path) and os.path.isfile(path),
    )

    conventional = _CONVENTIONAL_SRGB.get(slot)
    if conventional is not None and ref.srgb != conventional:
        log(f"Note: {slot} colour space is "
            f"{'sRGB' if ref.srgb else 'linear'} in Blender "
            f"(usually {'sRGB' if conventional else 'linear'}) - honouring Blender.")

    return ref


def load_sidecar(path: str):
    """Returns (Sidecar, error_message). One of the two is always None."""
    if not path or not os.path.isfile(path):
        return None, "No sidecar .json selected."

    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except Exception as e:
        return None, f"Could not read sidecar: {e}"

    if not isinstance(doc, dict):
        return None, "Sidecar is not a JSON object."

    version = doc.get("version")
    if version != SCHEMA_VERSION:
        return None, (f"Sidecar version {version} but this plugin expects {SCHEMA_VERSION}. "
                      "Re-run export_marmoset_sidecar.py in Blender.")

    raw_materials = doc.get("materials")
    if not isinstance(raw_materials, dict) or not raw_materials:
        return None, "Sidecar contains no materials."

    json_dir = os.path.dirname(os.path.abspath(path))

    materials: Dict[str, MaterialSpec] = {}
    for name, m in raw_materials.items():
        if not isinstance(m, dict):
            continue
        spec = MaterialSpec(
            name=name,
            workflow=m.get("workflow", "metalness"),
            scalars=dict(m.get("scalars") or {}),
            use_albedo_alpha=bool(m.get("use_albedo_alpha", False)),
            unresolved=list(m.get("unresolved") or []),
            extra_images=list(m.get("extra_images") or []),
            colors={k: list(v) for k, v in (m.get("colors") or {}).items()},
            sss_candidates=list(m.get("sss_candidates") or []),
        )
        for slot, entry in (m.get("slots") or {}).items():
            if isinstance(entry, dict):
                spec.slots[slot] = _slot_from_entry(slot, entry, json_dir)
        materials[name] = spec

    sc = Sidecar(
        path=path,
        version=version,
        generator=doc.get("generator", "?"),
        blend_file=doc.get("blend_file", ""),
        materials=materials,
        objects={k: list(v) for k, v in (doc.get("objects") or {}).items()},
    )

    log(f"Sidecar: {len(sc.materials)} materials from {sc.generator}")
    return sc, None


# ----------------------------------------------------------------------
# Relinking
#
# Blender records where a texture was when the .blend was made. That path is
# often wrong on another machine, on another drive, or after the library was
# moved - and it is always wrong for images packed into the .blend. Pointing at
# a folder of loose textures and rebinding by filename fixes all of those.
# ----------------------------------------------------------------------

def build_search_index(folder: str):
    """(by_filename, by_stem), both lower-cased. Shallowest match wins."""
    by_name = {}
    by_stem = {}
    if not folder or not os.path.isdir(folder):
        return by_name, by_stem

    for root, _dirs, files in os.walk(folder):
        for f in files:
            stem, ext = os.path.splitext(f)
            if ext.lower() not in IMAGE_EXTS:
                continue
            full = os.path.join(root, f)
            by_name.setdefault(f.lower(), full)
            by_stem.setdefault(stem.lower(), full)

    return by_name, by_stem


def relink_missing(sidecar, folder: str):
    """
    Rebind every slot whose file is missing to a same-named file under `folder`.
    Returns (relinked_count, still_missing_count).
    """
    by_name, by_stem = build_search_index(folder)
    if not by_name:
        return 0, len(sidecar.missing_files())

    relinked = 0
    still_missing = 0

    for spec in sidecar.materials.values():
        for ref in spec.slots.values():
            if ref.exists:
                continue

            base = os.path.basename((ref.path or "").replace("\\", "/"))
            stem = os.path.splitext(base)[0]

            hit = by_name.get(base.lower()) or by_stem.get(stem.lower())
            if hit:
                ref.path = os.path.normpath(hit)
                ref.exists = True
                ref.warning = ""
                relinked += 1
            else:
                still_missing += 1

    if relinked:
        log(f"Relinked {relinked} textures from {folder}"
            + (f" ({still_missing} still missing)" if still_missing else ""))

    return relinked, still_missing
