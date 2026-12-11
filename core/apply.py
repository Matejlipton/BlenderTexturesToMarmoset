from dataclasses import dataclass

from util.log import log
from core.toolbag_api import (
    find_material_by_name,
    get_or_create_material,
    set_albedo,
    set_normal,
    set_microsurface_roughness,
    set_microsurface_gloss,
    set_reflectivity_metalness,
    set_reflectivity_adv_metalness,
    set_emissive,
    set_occlusion,
    set_alpha_map,
    enable_albedo_alpha_opacity,
    set_anisotropy_direction_map,
)


@dataclass
class ApplyResult:
    linked_materials: int
    linked_maps: int
    created_materials: int


def apply_plan(plan) -> ApplyResult:
    linked_materials = 0
    linked_maps = 0
    created_materials = 0

    for item in plan.items:
        mat = find_material_by_name(item.material_name)

        if not mat and item.create_if_missing:
            mat, created = get_or_create_material(item.material_name)
            if created:
                created_materials += 1
                log(f"Created material: {item.material_name}")

        if not mat:
            log(f"Material not found: {item.material_name}")
            continue

        slots = item.slots
        per_mat = 0

        def ref(name):
            return slots.get(name)

        # ---- Albedo -------------------------------------------------
        r = ref("albedo")
        if r:
            if set_albedo(mat, r.path, srgb=r.srgb):
                per_mat += 1
            else:
                log(f"Failed to set albedo on {item.material_name}")

        # ---- Normal -------------------------------------------------
        # flip_green comes from Blender. Marmoset and Blender are both
        # OpenGL (+Y), so a Blender-sourced normal needs no flip.
        r = ref("normal")
        if r:
            flip = r.flip_green
            if item.flags.get("force_flip_green", False):
                flip = True
            if set_normal(mat, r.path, flip, srgb=r.srgb):
                per_mat += 1
            else:
                log(f"Failed to set normal on {item.material_name}")

        # ---- Microsurface -------------------------------------------
        r = ref("roughness")
        if r:
            if set_microsurface_roughness(mat, r.path, channel=r.channel, srgb=r.srgb):
                per_mat += 1
            else:
                log(f"Failed to set roughness on {item.material_name}")

        r = ref("glossiness")
        if r:
            if set_microsurface_gloss(mat, r.path, srgb=r.srgb):
                per_mat += 1
            else:
                log(f"Failed to set glossiness on {item.material_name}")

        # ---- Reflectivity -------------------------------------------
        # A specular map from Blender ALWAYS means Adv. Metalness, with or
        # without a metallic map beside it.
        #
        # Principled BSDF has no spec/gloss workflow: "Specular IOR Level" is
        # the dielectric F0 term inside a metalness model, and Adv. Metalness
        # is Toolbag's exact counterpart. Toolbag's plain "Specular"
        # reflectivity is the legacy spec/gloss workflow, where the map is an
        # RGB reflectance colour - feeding a Blender specular map into it
        # looks wrong, because it means something different.
        m_ref = ref("metallic")
        s_ref = ref("specular")

        if s_ref:
            expected = (1 if m_ref else 0) + 1
            n = set_reflectivity_adv_metalness(
                mat,
                m_ref.path if m_ref else "",
                s_ref.path,
                metalness_channel=m_ref.channel if m_ref else None,
                specular_channel=s_ref.channel,
                metalness_srgb=m_ref.srgb if m_ref else None,
                specular_srgb=s_ref.srgb,
            )
            per_mat += n
            if n < expected:
                log(f"Adv. Metalness only linked {n}/{expected} maps on {item.material_name}")
        elif m_ref:
            if set_reflectivity_metalness(mat, m_ref.path, channel=m_ref.channel, srgb=m_ref.srgb):
                per_mat += 1
            else:
                log(f"Failed to set metalness on {item.material_name}")

        # ---- Emissive -----------------------------------------------
        r = ref("emissive")
        if r:
            if set_emissive(mat, r.path, srgb=r.srgb):
                per_mat += 1
            else:
                log(f"Failed to set emissive on {item.material_name}")

        # ---- Occlusion ----------------------------------------------
        r = ref("occlusion")
        if r:
            if set_occlusion(mat, r.path, channel=r.channel):
                per_mat += 1
            else:
                log(f"Failed to set occlusion on {item.material_name}")

        # ---- Transparency -------------------------------------------
        # Blender told us whether opacity is a separate map or the albedo's
        # own alpha channel, so there is nothing to infer.
        r = ref("opacity")
        if r:
            if set_alpha_map(mat, r.path, threshold=0.5, channel=r.channel):
                per_mat += 1
            else:
                log(f"Failed to set Alpha Map on {item.material_name}")
            enable_albedo_alpha_opacity(mat, False)
        elif item.use_albedo_alpha:
            if not enable_albedo_alpha_opacity(mat, True):
                log(f"Could not enable Use Albedo Alpha on {item.material_name}")

        # ---- Anisotropy ---------------------------------------------
        r = ref("anisotropic")
        if r:
            if set_anisotropy_direction_map(mat, r.path, srgb=r.srgb):
                per_mat += 1
            else:
                log(f"Failed to set anisotropy on {item.material_name}")

        if per_mat > 0:
            linked_materials += 1
            linked_maps += per_mat

    return ApplyResult(
        linked_materials=linked_materials,
        linked_maps=linked_maps,
        created_materials=created_materials,
    )
