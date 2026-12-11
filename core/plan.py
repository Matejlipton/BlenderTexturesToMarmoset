"""
Join sidecar materials to the materials actually present in the Toolbag scene,
and filter them by the UI checkboxes.

Replaces the old filename matcher: the name join is the only fuzzy step left,
and everything else comes from Blender as fact.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from util.log import log
from core.sidecar import MaterialSpec, SlotRef
from core.toolbag_api import (
    get_all_material_names,
    get_selected_material_name,
)

# UI checkbox -> sidecar slot
_SLOT_FLAGS = {
    "albedo": "use_albedo",
    "normal": "use_normal",
    "roughness": "use_roughness",
    "glossiness": "use_glossiness",
    "metallic": "use_metallic",
    "specular": "use_specular",
    "emissive": "use_emissive",
    "opacity": "use_opacity",
    "occlusion": "use_occlusion",
    "anisotropic": "use_anisotropic",
}

# Slots worth warning about when absent: without them the material renders on a
# flat constant, so you need to type a value into Toolbag by hand.
IMPORTANT_SLOTS = ("albedo", "roughness")


@dataclass
class ApplyItem:
    material_name: str
    source_name: str          # material name as it was in Blender
    workflow: str
    slots: Dict[str, SlotRef]
    use_albedo_alpha: bool
    flags: Dict
    create_if_missing: bool

    def describe(self) -> str:
        import os
        parts = []
        for k in sorted(self.slots):
            ref = self.slots[k]
            bit = f"{k}={os.path.basename(ref.path)}"
            if ref.channel:
                bit += f"({ref.channel})"
            parts.append(bit)
        if self.use_albedo_alpha:
            parts.append("opacity=albedo-alpha")
        return ", ".join(parts)


@dataclass
class ApplyPlan:
    items: List[ApplyItem] = field(default_factory=list)
    unmatched: List[str] = field(default_factory=list)
    skipped_missing: List[Tuple[str, str, str]] = field(default_factory=list)
    # (material, slot, blender hint) for slots that have no texture at all
    needs_value: List[Tuple[str, str, str]] = field(default_factory=list)
    # Matched a scene material fine, but every texture was missing or filtered
    # out. Tracked separately so the status line cannot blame name matching.
    matched_but_empty: List[str] = field(default_factory=list)

    def total_maps(self) -> int:
        return sum(len(i.slots) for i in self.items)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _match_material(source_name: str, material_names: List[str]) -> Optional[str]:
    """
    Blender name -> Toolbag material name.

    FBX round-tripping can rename things, so four passes, most exact first.
    """
    # 1. exact
    if source_name in material_names:
        return source_name

    lowered = {m.lower(): m for m in material_names}
    normed = {}
    for m in material_names:
        normed.setdefault(_norm(m), m)

    # 2. case-insensitive exact
    hit = lowered.get(source_name.lower())
    if hit:
        return hit

    # 3. normalised (drops spaces, dots, dashes that FBX likes to mangle)
    hit = normed.get(_norm(source_name))
    if hit:
        return hit

    return None


def _match_via_objects(source_name: str, objects: Dict[str, List[str]],
                       material_names: List[str]) -> Optional[str]:
    """
    Diagnostic fallback: if a Blender object used this material and an object of
    that name exists in the scene, its material is very likely the target.
    """
    normed = {}
    for m in material_names:
        normed.setdefault(_norm(m), m)

    for obj_name, mats in objects.items():
        if source_name not in mats:
            continue
        hit = normed.get(_norm(obj_name))
        if hit:
            log(f"Matched '{source_name}' -> '{hit}' via object name '{obj_name}'.")
            return hit
    return None


def _filter_slots(spec: MaterialSpec, flags: Dict,
                  skipped_missing: List[Tuple[str, str, str]]) -> Dict[str, SlotRef]:
    out: Dict[str, SlotRef] = {}

    for slot, ref in spec.slots.items():
        if slot == "subsurface":
            continue  # reported only; Toolbag's Transmission slot is left alone
        flag = _SLOT_FLAGS.get(slot)
        if flag and not flags.get(flag, False):
            continue
        if not ref.exists:
            skipped_missing.append((spec.name, slot, ref.path))
            continue
        out[slot] = ref

    # Adv. Metalness needs both; drop a lone specular if metallic was filtered out
    if spec.workflow == "adv_metalness" and "specular" in out and "metallic" not in out:
        if not flags.get("use_specular", False):
            out.pop("specular")

    return out


def build_apply_plan(sidecar, flags: Dict) -> ApplyPlan:
    plan = ApplyPlan()

    selected_only = bool(flags.get("selected_only", False))
    create_missing = bool(flags.get("create_missing_materials", False))

    material_names = get_all_material_names()

    target_filter = None
    if selected_only:
        target_filter = get_selected_material_name()
        if not target_filter:
            log("No selected material.")
            return plan

    for source_name, spec in sorted(sidecar.materials.items()):
        match = _match_material(source_name, material_names)
        if not match:
            match = _match_via_objects(source_name, sidecar.objects, material_names)

        create_it = False
        if not match:
            if create_missing and not selected_only:
                match = source_name
                create_it = True
            else:
                plan.unmatched.append(source_name)
                continue

        if target_filter and match != target_filter:
            continue

        slots = _filter_slots(spec, flags, plan.skipped_missing)

        use_alpha = spec.use_albedo_alpha and bool(flags.get("use_albedo_alpha_opacity", True))

        if not slots and not use_alpha:
            if spec.slots:
                plan.matched_but_empty.append(match)
            continue

        for slot in IMPORTANT_SLOTS:
            flag = _SLOT_FLAGS.get(slot)
            if flag and not flags.get(flag, False):
                continue
            if slot in slots:
                continue
            if any(u.get("slot") == slot for u in spec.unresolved):
                continue  # already reported as unresolved, do not say it twice
            plan.needs_value.append((match, slot, spec.blender_hint(slot)))

        plan.items.append(
            ApplyItem(
                material_name=match,
                source_name=source_name,
                workflow=spec.workflow,
                slots=slots,
                use_albedo_alpha=use_alpha,
                flags=flags,
                create_if_missing=create_it,
            )
        )

    if selected_only and not plan.items:
        log(f"Sidecar has no material matching the selected material '{target_filter}'.")

    return plan
