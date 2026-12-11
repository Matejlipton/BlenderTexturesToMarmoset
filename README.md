# BlenderTexturesToMarmoset

Carries Blender material set-up into Marmoset Toolbag 5 exactly, instead of
guessing it from filenames.

A Blender script writes a `.marmoset.json` sidecar describing every material's
shader graph. A Toolbag plugin reads that sidecar and plugs the textures into
the right slots.

## Why

Marmoset's FBX importer has to guess how a material was set up, and it gets the
common case wrong: a Blender material with **both** a metallic and a specular
map is imported as *Specular Glossiness* when the correct answer is
**Adv. Metalness**.

No interchange format can express that. `UsdPreviewSurface` gates on
`useSpecularWorkflow` — metallic *or* specular, never both — and glTF's
`pbrMetallicRoughness` has the same limitation. A sidecar can.

Reading the graph directly also gets things filenames structurally cannot:

| From the shader graph | Result |
|---|---|
| `Separate Color` node | the exact packed channel per slot (ORM/RMA and friends) |
| `image.colorspace_settings` | authoritative sRGB per texture, not per convention |
| albedo's `Alpha` output → `Alpha` socket | `Use Albedo Alpha` instead of a separate alpha map |
| `Normal Map` node | strength, and no green flip (Blender and Toolbag are both OpenGL +Y) |
| `Invert` node | recorded |
| `Mix` / `Math` / `ColorRamp` chains | reported as **unresolved**, never approximated |

Nothing is ever guessed. A slot the script cannot follow is reported so you can
set it by hand.

## Install

Copy this folder into your Toolbag user plugin folder:

```
%LOCALAPPDATA%\Marmoset Toolbag 5\plugins\BlenderTexturesToMarmoset\
```

It then appears in Toolbag's **Plugins** menu. (Toolbag treats any top-level
folder containing `__main__.py` as one plugin.)

## Use

1. **In Blender** — open your .blend, Scripting tab → Open →
   `blender/export_marmoset_sidecar.py` → Run Script.
   It writes `<yourfile>.marmoset.json` next to the .blend. Textures packed
   into the .blend are written out verbatim to `<yourfile>_textures/` so Toolbag
   can load them.
2. Export your FBX as usual.
3. **In Toolbag** — import the FBX, open the plugin, pick the `.json`, press
   **Apply textures**.

If the textures moved since the .blend was made (or live on a drive this
machine does not have), set **Texture folder** and they are relinked by
filename.

## What it reports

Anything needing attention shows in the plugin window and in `log.txt`:

- `MISSING` — the texture is not on disk
- `NO MATCH` — no material of that name in the scene
- `UNRESOLVED` — the node chain could not be followed
- `NO COLOR` / `NO ROUGH` — no texture for that slot, with Blender's constant
  so you know what to type
- `SSS?` — subsurface textures or a non-zero Subsurface Weight in Blender.
  **Reported only** — the Transmission slot is never written.

## Layout

```
__main__.py                        entry point
config/defaults.py                 checkbox defaults
core/sidecar.py                    reads + validates the JSON, relinks textures
core/plan.py                       joins sidecar materials to scene materials
core/apply.py                      per-slot dispatch
core/toolbag_api.py                every mset call lives here
ui/window.py                       the plugin window
blender/export_marmoset_sidecar.py the Blender half
tests/                             headless test harness
```

## Tests

The whole pipeline runs headless — `stub_mset.py` fakes `mset` with real
subroutine and field validation, so the Toolbag half is testable without
launching Toolbag.

```bash
python tests/e2e_bridge.py
```

To regenerate the fixture from scratch you need Blender:

```bash
blender --background --factory-startup --python tests/make_fixture.py -- tests
blender --background --factory-startup tests/fixture.blend --python blender/export_marmoset_sidecar.py
python tests/e2e_bridge.py
```

The fixture covers metallic+specular, specular-only, packed ORM channels,
albedo-alpha opacity, inverted roughness, object-space normals, unresolvable
node chains, and the four subsurface shapes.

## Notes

- Verified against Blender 5.0.1 and 5.2.0 LTS, Marmoset Toolbag 5.03.
- Principled BSDF socket names moved between 3.x, 4.x and 5.x
  (`Specular` → `Specular IOR Level`), so each slot tries a candidate list.
- Principled BSDF has no AO input, so occlusion usually cannot be derived from
  the graph. Unused textures are listed under `extra_images` rather than
  silently dropped.

## License

MIT - see [LICENSE](LICENSE).
