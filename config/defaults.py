DEFAULTS = {
    # Which slots from the sidecar to apply
    "use_albedo": True,
    "use_albedo_alpha_opacity": True,   # honour Blender's "alpha from albedo image"
    "use_normal": True,
    "use_roughness": True,
    "use_glossiness": True,
    "use_metallic": True,
    "use_specular": True,               # needed for Adv. Metalness
    "use_emissive": True,
    "use_opacity": True,
    "use_occlusion": True,
    "use_anisotropic": False,
    "use_subsurface": True,

    # Blender and Marmoset are both OpenGL (+Y), so Blender-sourced normals
    # need no green-channel flip. The sidecar carries the real value; this is
    # only a manual override for the odd DirectX-baked map.
    "force_flip_green": False,

    "selected_only": False,
    "create_missing_materials": True,
}
