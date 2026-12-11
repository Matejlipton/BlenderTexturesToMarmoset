"""Minimal fake `mset` module so the plugin can be exercised outside Toolbag."""
import sys, types

# ---------------- material model ----------------

REFLECTIVITY_FIELDS = {
    "Metalness": ["Metalness Map", "Metalness", "Channel", "Invert"],
    "Adv. Metalness": ["Metalness Map", "Metalness", "Channel", "Invert", "Specular Map", "Specular"],
    "Specular": ["Specular Map", "Specular Color", "Intensity", "Channel", "Conserve Energy"],
}
BLOCK_FIELDS = {
    "albedo": {"Albedo": ["Albedo Map", "Color"]},
    "surface": {"*": ["Normal Map", "Flip Y", "Height Map"]},
    "microsurface": {"Roughness": ["Roughness Map", "Roughness", "Channel"],
                     "Gloss": ["Gloss Map", "Gloss", "Channel"]},
    "reflectivity": REFLECTIVITY_FIELDS,
    "emissive": {"Emissive": ["Emissive Map", "Intensity", "Color"]},
    "occlusion": {"*": ["Occlusion Map", "Channel"]},
    "transparency": {"Cutout": ["Alpha Map", "Use Albedo Alpha", "Threshold", "Alpha", "Channel"]},
    "reflection": {"Anisotropic": ["Direction Map", "Anisotropy"]},
    # Field list read off the real Toolbag UI screenshot.
    "transmission": {"Subsurface Scattering": [
        "Scatter Map", "Scatter Depth (mm)", "Fuzz Map", "Fuzz",
        "Mask Fuzz with Gloss", "Use Translucency",
        "Mask Map", "Channel", "Mask", "Invert", "Use Albedo Alpha",
    ]},
}


class _Field:
    def __init__(self): self.sRGB = False


class Subroutine:
    def __init__(self, block, shader):
        self.block, self.shader = block, shader
        self.values, self._fields = {}, {}

    @property
    def name(self):
        """Real API: the shader name attached to this subroutine (read-only)."""
        return self.shader

    def _names(self):
        variants = BLOCK_FIELDS.get(self.block, {})
        return list(variants.get(self.shader) or variants.get("*") or [])

    def getFieldNames(self): return self._names()

    def setField(self, name, value):
        if name not in self._names():
            raise RuntimeError(f"no field {name!r} on {self.block}/{self.shader}")
        self.values[name] = value

    def getField(self, name):
        return self._fields.setdefault(name, _Field())


# Set True to emulate a build where setSubroutine()/getSubroutine() refuse the
# transmission slot and only the Material.transmission property works.
TRANSMISSION_PROPERTY_ONLY = False


class Material:
    def __init__(self, name=""):
        self.name = name
        self.subs = {}
        _SCENE.append(self)

    @property
    def transmission(self):
        return self.subs.get("transmission")

    @transmission.setter
    def transmission(self, sub):
        if not isinstance(sub, Subroutine):
            raise RuntimeError("The attribute value must be a MaterialSubroutine")
        new = Subroutine(sub.block, sub.shader)
        self.subs["transmission"] = new

    def setSubroutine(self, block, shader):
        if TRANSMISSION_PROPERTY_ONLY and block in ("transmission", "transmissivity", "subsurface"):
            raise RuntimeError(f"'subroutine' must be one of: ... (not {block!r})")
        variants = BLOCK_FIELDS.get(block)
        if variants is None:
            raise RuntimeError(f"unknown block {block!r}")
        if shader not in variants and "*" not in variants:
            raise RuntimeError(f"unknown shader {shader!r} for {block!r}")
        self.subs[block] = Subroutine(block, shader)

    def getSubroutine(self, block):
        if TRANSMISSION_PROPERTY_ONLY and block in ("transmission", "transmissivity", "subsurface"):
            raise RuntimeError(f"invalid subroutine {block!r}")
        if block not in self.subs:
            variants = BLOCK_FIELDS.get(block)
            if not variants:
                raise RuntimeError(f"unknown block {block!r}")
            default = "*" if "*" in variants else list(variants)[0]
            self.subs[block] = Subroutine(block, default)
        return self.subs[block]

    def duplicate(self, name=""):
        m = Material(name or (self.name + " copy"))
        for k, v in self.subs.items():
            nv = Subroutine(v.block, v.shader); nv.values = dict(v.values)
            m.subs[k] = nv
        return m

    def destroy(self):
        if self in _SCENE:
            _SCENE.remove(self)

    def dump(self):
        out = []
        for block, sub in sorted(self.subs.items()):
            for k, v in sorted(sub.values.items()):
                if isinstance(v, str) and ("Map" in k):
                    import os
                    v = os.path.basename(v)
                out.append(f"      {block}/{sub.shader}: {k} = {v}")
        return "\n".join(out)


_SCENE = []


def reset_scene(names):
    _SCENE.clear()
    for n in names:
        Material(n)


def getAllMaterials(): return list(_SCENE)
def getSelectedMaterial(): return None
def showOpenFolderDialog(): return ""


# ---------------- UI stubs ----------------

class _Ctl:
    def __init__(self, *a, **k):
        self.text = self.label = self.title = ""
        self.value = None
        self.fixedWidth = self.width = self.height = 0
        self.onClick = self.onChange = self.onSelect = None
    def setMonospaced(self, m): pass


class UILabel(_Ctl): pass
class UIButton(_Ctl):
    def __init__(self, text=""): super().__init__(); self.text = text
class UICheckBox(_Ctl):
    def __init__(self): super().__init__(); self.value = False
class UITextField(_Ctl):
    def __init__(self): super().__init__(); self.value = ""; self.readOnly = False


class UIListBox(_Ctl):
    def __init__(self):
        super().__init__(); self.items = []; self.selectedItem = -1
    def addItem(self, item): self.items.append(item)
    def clearItems(self): self.items = []; self.selectedItem = -1
    def selectItemByName(self, name):
        if name in self.items: self.selectedItem = self.items.index(name)
    def selectNone(self): self.selectedItem = -1


class UIWindow(_Ctl):
    def __init__(self):
        super().__init__(); self.elements = []; self.visible = False; self.width = 520
    def addElement(self, c): self.elements.append(c)
    def getElements(self): return list(self.elements)
    def clearElements(self): self.elements = []
    def addReturn(self): pass
    def addSpace(self, w): pass
    def addStretchSpace(self): pass
    def close(self): pass


class UIScrollBox(_Ctl):
    def __init__(self): super().__init__(); self.containedControl = UIWindow()


def install():
    m = types.ModuleType("mset")
    for k, v in globals().items():
        if not k.startswith("_"):
            setattr(m, k, v)
    sys.modules["mset"] = m
    return m
