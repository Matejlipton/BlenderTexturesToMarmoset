import os
import mset  # type: ignore

from util.log import log
from config.defaults import DEFAULTS
from core.sidecar import load_sidecar, relink_missing
from core.plan import build_apply_plan
from core.apply import apply_plan


PLUGIN_TITLE = "Textures to materials v2.0 (Blender bridge)"
FOOTER_TEXT = "BlenderTexturesToMarmoset"

_WINDOW_SINGLETON = None

# Issue lines shown in the window. They are created once and only ever have
# their .text set - the window layout is never rebuilt, because both
# UIScrollBox and a clearElements() rebuild failed to render in Toolbag.
REPORT_LINES = 12
REPORT_WIDTH = 74

# Short prefixes so the columns stay aligned in the issue list.
_SLOT_LABEL = {"albedo": "NO COLOR", "roughness": "NO ROUGH"}


class TexturesToMaterialsWindow:
    def __init__(self):
        self.window = mset.UIWindow()
        self.window.title = PLUGIN_TITLE

        self.window.width = 560
        self.window.visible = False

        # Margins
        self._pad_l = 12
        self._pad_r = 12
        self._content_w = self.window.width - (self._pad_l + self._pad_r)

        # Columns
        self._col_num = 22
        self._col_label = 120

        # Indents
        self._divider_indent = self._pad_l + self._col_num + 6
        self._divider_w = 380

        self._map_indent = self._pad_l + self._col_num + 10
        self._child_indent = self._map_indent + 24

        # Controls
        self.json_field = mset.UITextField()
        try:
            self.json_field.readOnly = True
        except Exception:
            pass

        self.btn_set_json = mset.UIButton("Pick .json")

        self.tex_field = mset.UITextField()
        try:
            self.tex_field.readOnly = True
        except Exception:
            pass
        self.btn_set_tex = mset.UIButton("Pick folder")

        self.cb_selected_only = mset.UICheckBox()

        self.cb_albedo = mset.UICheckBox()
        self.cb_albedo_alpha = mset.UICheckBox()
        self.cb_normal = mset.UICheckBox()
        self.cb_force_flip = mset.UICheckBox()
        self.cb_roughness = mset.UICheckBox()
        self.cb_glossiness = mset.UICheckBox()
        self.cb_metallic = mset.UICheckBox()
        self.cb_specular = mset.UICheckBox()
        self.cb_emissive = mset.UICheckBox()
        self.cb_opacity = mset.UICheckBox()
        self.cb_occlusion = mset.UICheckBox()
        self.cb_anisotropic = mset.UICheckBox()
        self.cb_subsurface = mset.UICheckBox()

        self.cb_create_missing = mset.UICheckBox()

        self.btn_preview = mset.UIButton("Preview matches")
        self.btn_apply = mset.UIButton("Apply textures")
        self.btn_close = mset.UIButton("Close")

        self.status = mset.UILabel()
        self.status2 = mset.UILabel()

        self._report_labels = []
        for _ in range(REPORT_LINES):
            lbl = mset.UILabel()
            try:
                lbl.setMonospaced(True)
            except Exception:
                pass
            self._report_labels.append(lbl)

        self._w_btn_folder = 110
        self._w_btn_main = 130
        self._w_btn_close = 90

        try:
            self.btn_set_json.fixedWidth = self._w_btn_folder
            self.btn_set_tex.fixedWidth = self._w_btn_folder
            self.btn_preview.fixedWidth = self._w_btn_main
            self.btn_apply.fixedWidth = self._w_btn_main
            self.btn_close.fixedWidth = self._w_btn_close
        except Exception:
            pass

        self._build_ui()

    # ------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------

    def _spacer(self, w: int):
        s = mset.UILabel()
        s.text = ""
        s.fixedWidth = w
        return s

    def _divider(self, width: int):
        lbl = mset.UILabel()
        lbl.text = "_" * 80
        lbl.fixedWidth = width
        return lbl

    def _set_status(self, txt: str, second: str = ""):
        self.status.text = txt or ""
        self.status2.text = second or ""
        log(txt or "")
        if second:
            log(second)

    def _set_report_lines(self, lines):
        """Write issue lines into the fixed label pool, blanking the rest."""
        shown = list(lines[:REPORT_LINES])
        if len(lines) > REPORT_LINES:
            shown[-1] = f"... and {len(lines) - REPORT_LINES + 1} more - see log.txt"

        for i, lbl in enumerate(self._report_labels):
            lbl.text = shown[i] if i < len(shown) else ""

    @staticmethod
    def _fit(prefix: str, subject: str, detail: str = "") -> str:
        """One issue line, trimmed to the label width."""
        line = f"{prefix:<11} {subject}"
        if detail:
            line += f"  {detail}"
        if len(line) > REPORT_WIDTH:
            line = line[:REPORT_WIDTH - 1] + "…"
        return line

    def _get_json(self) -> str:
        return (self.json_field.value or "").strip()

    def _get_tex_folder(self) -> str:
        return (self.tex_field.value or "").strip()

    def _get_flags(self) -> dict:
        return {
            "selected_only": bool(self.cb_selected_only.value),

            "use_albedo": bool(self.cb_albedo.value),
            "use_albedo_alpha_opacity": bool(self.cb_albedo_alpha.value),
            "use_normal": bool(self.cb_normal.value),
            "force_flip_green": bool(self.cb_force_flip.value),
            "use_roughness": bool(self.cb_roughness.value),
            "use_glossiness": bool(self.cb_glossiness.value),
            "use_metallic": bool(self.cb_metallic.value),
            "use_specular": bool(self.cb_specular.value),
            "use_emissive": bool(self.cb_emissive.value),
            "use_opacity": bool(self.cb_opacity.value),
            "use_occlusion": bool(self.cb_occlusion.value),
            "use_anisotropic": bool(self.cb_anisotropic.value),
            "use_subsurface": bool(self.cb_subsurface.value),

            "create_missing_materials": bool(self.cb_create_missing.value),
        }

    def _on_set_json(self):
        try:
            picked = mset.showOpenFileDialog(["json"])
        except Exception:
            try:
                picked = mset.showOpenFileDialog()
            except Exception:
                picked = ""

        if picked and os.path.isfile(picked):
            self.json_field.value = picked
            self._set_status(f"Sidecar set: {os.path.basename(picked)}")
        else:
            self._set_status("No .json selected.")

    def _on_set_tex_folder(self):
        try:
            folder = mset.showOpenFolderDialog()
        except Exception:
            folder = ""

        if folder and os.path.isdir(folder):
            self.tex_field.value = folder
            self._set_status(f"Texture folder set: {os.path.basename(folder.rstrip(chr(92) + '/'))}")
        else:
            self._set_status("No texture folder selected.")

    def _build_plan(self):
        path = self._get_json()
        flags = self._get_flags()

        sidecar, err = load_sidecar(path)
        if err:
            self._set_report_lines([err])
            return None, None, err

        # Rebind anything whose recorded path is gone - packed images, a moved
        # library, or textures that live on a drive this machine does not have.
        tex_folder = self._get_tex_folder()
        if tex_folder and sidecar.missing_files():
            relinked, still = relink_missing(sidecar, tex_folder)
            if relinked:
                self._set_status(f"Relinked {relinked} textures from the texture folder."
                                 + (f" {still} still missing." if still else ""))

        plan = build_apply_plan(sidecar, flags)
        if not plan.items:
            self._report(None, sidecar, plan)

            # Diagnose in order of what is actually most likely, so the message
            # never blames the wrong thing.
            if plan.skipped_missing:
                n = len(plan.skipped_missing)
                total = sum(len(m.slots) for m in sidecar.materials.values())
                if n == total:
                    if not self._get_tex_folder():
                        return None, sidecar, (
                            f"All {n} textures are missing on disk (Blender recorded "
                            "them elsewhere, or they are packed). Pick a texture "
                            "folder above to relink them by filename."
                        )
                    return None, sidecar, (
                        f"All {n} textures still missing - no filename matches in "
                        "the texture folder (see log for what it looked for)."
                    )
                return None, sidecar, f"{n} of {total} textures missing on disk (see log)."

            if plan.matched_but_empty:
                return None, sidecar, (
                    f"{len(plan.matched_but_empty)} materials matched but no maps "
                    "were enabled for them (check the map checkboxes)."
                )

            if plan.unmatched:
                return None, sidecar, (
                    f"No scene materials matched any of the {len(plan.unmatched)} "
                    "in the sidecar, e.g. " + ", ".join(plan.unmatched[:3]) + " (see log)"
                )

            return None, sidecar, "Nothing to apply (check the map checkboxes)."

        return plan, sidecar, None

    def _report(self, plan, sidecar, diag=None):
        """Everything that needs attention goes to the log, summary to status."""
        diag = diag if diag is not None else plan
        log("----- Sidecar report start -----")
        for item in (plan.items if plan else []):
            note = "" if item.source_name == item.material_name else f" (blender: {item.source_name})"
            log(f"[Plan] {item.material_name}{note} [{item.workflow}] -> {item.describe()}"
                f" | create={item.create_if_missing}")

        for name, slot, reason in sidecar.unresolved():
            log(f"[Unresolved] {name}.{slot}: {reason} - set this one by hand")

        for name, slot, path in diag.skipped_missing:
            log(f"[Missing file] {name}.{slot}: {path}")

        for name in diag.matched_but_empty:
            log(f"[No maps] '{name}' matched a scene material but had no usable textures")

        for name in diag.unmatched:
            log(f"[Unmatched] sidecar material '{name}' has no material in the scene")

        for name, spec in sorted(sidecar.materials.items()):
            for extra in spec.extra_images:
                log(f"[Extra image] {name}: '{extra.get('label')}' {extra.get('path_rel')}"
                    " - not connected to the BSDF, assign by hand if needed")
            for key, val in sorted(spec.scalars.items()):
                log(f"[Constant] {name}.{key} = {val} (not applied)")
        log("----- Sidecar report end -----")

        # Issue lines for the window, blocking problems first.
        issues = []

        for name, slot, path in diag.skipped_missing:
            issues.append(self._fit("MISSING", f"{name}.{slot}",
                                    os.path.basename(path) or "?"))

        for name in diag.unmatched:
            issues.append(self._fit("NO MATCH", name, "no such material in scene"))

        for name in diag.matched_but_empty:
            issues.append(self._fit("NO MAPS", name, "matched, but nothing to apply"))

        for name, slot, reason in sidecar.unresolved():
            issues.append(self._fit("UNRESOLVED", f"{name}.{slot}", reason))

        # No texture at all for a slot that matters - you must type a value in.
        for name, slot, hint in getattr(diag, "needs_value", []):
            issues.append(self._fit(_SLOT_LABEL.get(slot, "NO " + slot.upper()), name,
                                    hint or "set a value by hand"))

        # Subsurface is never applied - Blender's SSS set-up has no clean
        # equivalent in Toolbag's Transmission slot, so just say what is there.
        if self.cb_subsurface.value:
            for name, detail in sidecar.sss_findings():
                issues.append(self._fit("SSS?", name, detail))

        self._set_report_lines(issues)

        bits = []
        if sidecar.unresolved():
            bits.append(f"{len(sidecar.unresolved())} unresolved")
        if diag.skipped_missing:
            bits.append(f"{len(diag.skipped_missing)} missing files")
        if diag.unmatched:
            bits.append(f"{len(diag.unmatched)} unmatched")
        if getattr(diag, "needs_value", None):
            bits.append(f"{len(diag.needs_value)} need a value")
        if self.cb_subsurface.value and sidecar.sss_findings():
            bits.append(f"{len(sidecar.sss_findings())} with SSS in Blender")

        if not bits:
            self._set_report_lines(["No issues - everything resolved."])
            return ""
        return "Needs attention: " + ", ".join(bits) + " - details below."

    def _on_preview(self):
        plan, sidecar, err = self._build_plan()
        if err:
            self._set_status(err)
            return

        second = self._report(plan, sidecar)
        adv = sum(1 for i in plan.items if i.workflow == "adv_metalness")
        self._set_status(
            f"Would link {plan.total_maps()} maps across {len(plan.items)} materials"
            f" ({adv} Adv. Metalness).",
            second,
        )

    def _on_apply(self):
        plan, sidecar, err = self._build_plan()
        if err:
            self._set_status(err)
            return

        result = apply_plan(plan)
        # after apply, so anything apply discovered (e.g. SSS the API cannot
        # reach) shows up in the issue list too
        second = self._report(plan, sidecar)

        self._set_status(
            f"Linked {result.linked_maps} maps across {result.linked_materials} materials."
            f" Created: {result.created_materials}.",
            second,
        )

    def _on_close(self):
        try:
            self.window.close()
        except Exception:
            pass

    # ------------------------------------------------------------
    # UI
    # ------------------------------------------------------------

    def _build_ui(self):
        for t in [
            "1 In Blender: run blender/export_marmoset_sidecar.py, then export your FBX.",
            "2 In Toolbag: import the FBX, then pick the .marmoset.json below.",
            "3 Press “Apply textures”.",
        ]:
            self.window.addElement(self._spacer(self._pad_l))
            lbl = mset.UILabel()
            lbl.text = t
            lbl.fixedWidth = self._content_w
            self.window.addElement(lbl)
            self.window.addReturn()

        self.window.addSpace(8)

        self.window.addElement(self._spacer(self._divider_indent))
        self.window.addElement(self._divider(self._divider_w))
        self.window.addReturn()

        self.window.addSpace(10)

        # Section 1: sidecar
        self.window.addElement(self._spacer(self._pad_l))

        n1 = mset.UILabel()
        n1.text = "1"
        n1.fixedWidth = self._col_num
        self.window.addElement(n1)

        lbl_json = mset.UILabel()
        lbl_json.text = "Blender sidecar:"
        lbl_json.fixedWidth = self._col_label
        self.window.addElement(lbl_json)

        field_w = self._content_w - (self._col_num + self._col_label + self._w_btn_folder + 10)
        self.json_field.width = max(150, int(field_w))
        self.window.addElement(self.json_field)

        self.btn_set_json.onClick = self._on_set_json
        self.window.addElement(self.btn_set_json)
        self.window.addReturn()

        # Texture folder: used to relink any texture the sidecar points at but
        # that is not on disk. Optional - only needed when paths went stale.
        self.window.addElement(self._spacer(self._pad_l))
        self.window.addElement(self._spacer(self._col_num))

        lbl_tex = mset.UILabel()
        lbl_tex.text = "Texture folder:"
        lbl_tex.fixedWidth = self._col_label
        self.window.addElement(lbl_tex)

        self.tex_field.width = max(150, int(field_w))
        self.window.addElement(self.tex_field)

        self.btn_set_tex.onClick = self._on_set_tex_folder
        self.window.addElement(self.btn_set_tex)
        self.window.addReturn()

        self.window.addElement(self._spacer(self._pad_l + self._col_num + 6))
        lbl_hint = mset.UILabel()
        lbl_hint.text = "(optional - only if textures moved or were packed into the .blend)"
        lbl_hint.fixedWidth = self._content_w
        self.window.addElement(lbl_hint)
        self.window.addReturn()

        self.window.addSpace(10)

        self.window.addElement(self._spacer(self._divider_indent))
        self.window.addElement(self._divider(self._divider_w))
        self.window.addReturn()

        self.window.addSpace(10)

        # Section 2
        self.window.addElement(self._spacer(self._pad_l))

        n2 = mset.UILabel()
        n2.text = "2"
        n2.fixedWidth = self._col_num
        self.window.addElement(n2)

        lbl_assign = mset.UILabel()
        lbl_assign.text = "Assignment"
        lbl_assign.fixedWidth = self._col_label
        self.window.addElement(lbl_assign)
        self.window.addReturn()

        self.window.addElement(self._spacer(self._map_indent))
        self.cb_selected_only.label = "Apply to selected material only"
        self.cb_selected_only.value = DEFAULTS.get("selected_only", False)
        self.window.addElement(self.cb_selected_only)
        self.window.addReturn()

        def add_cb(cb, text: str, default: bool, indent: int):
            self.window.addElement(self._spacer(indent))
            cb.label = text
            cb.value = default
            self.window.addElement(cb)
            self.window.addReturn()

        add_cb(self.cb_albedo, "Albedo / Base Color", DEFAULTS["use_albedo"], self._map_indent)
        add_cb(self.cb_albedo_alpha, "Opacity from albedo alpha (when Blender says so)",
               DEFAULTS["use_albedo_alpha_opacity"], self._child_indent)

        add_cb(self.cb_normal, "Normal", DEFAULTS["use_normal"], self._map_indent)
        add_cb(self.cb_force_flip, "Force flip green (only for DirectX-baked maps)",
               DEFAULTS["force_flip_green"], self._child_indent)

        add_cb(self.cb_roughness, "Roughness", DEFAULTS["use_roughness"], self._map_indent)
        add_cb(self.cb_glossiness, "Glossiness", DEFAULTS["use_glossiness"], self._map_indent)
        add_cb(self.cb_metallic, "Metallic", DEFAULTS["use_metallic"], self._map_indent)
        add_cb(self.cb_specular, "Specular (with Metallic = Adv. Metalness)",
               DEFAULTS["use_specular"], self._map_indent)
        add_cb(self.cb_emissive, "Emissive", DEFAULTS["use_emissive"], self._map_indent)
        add_cb(self.cb_opacity, "Opacity (separate texture)", DEFAULTS["use_opacity"], self._map_indent)
        add_cb(self.cb_occlusion, "Occlusion", DEFAULTS["use_occlusion"], self._map_indent)
        add_cb(self.cb_anisotropic, "Anisotropic", DEFAULTS["use_anisotropic"], self._map_indent)
        add_cb(self.cb_subsurface, "Report subsurface (SSS) set up in Blender", DEFAULTS["use_subsurface"], self._map_indent)

        self.window.addSpace(10)

        self.window.addElement(self._spacer(self._map_indent))
        self.window.addElement(self._divider(300))
        self.window.addReturn()

        self.window.addSpace(10)

        add_cb(self.cb_create_missing, "Create materials when missing",
               DEFAULTS.get("create_missing_materials", True), self._map_indent)

        self.window.addSpace(12)

        self.window.addElement(self._spacer(self._divider_indent))
        self.window.addElement(self._divider(self._divider_w))
        self.window.addReturn()

        self.window.addSpace(10)

        # Section 3: buttons
        self.window.addElement(self._spacer(self._pad_l))

        n3 = mset.UILabel()
        n3.text = "3"
        n3.fixedWidth = self._col_num
        self.window.addElement(n3)

        self.btn_preview.onClick = self._on_preview
        self.window.addElement(self.btn_preview)

        self.window.addSpace(12)

        self.btn_apply.onClick = self._on_apply
        self.window.addElement(self.btn_apply)

        used = self._col_num + self._w_btn_main + 12 + self._w_btn_main + self._w_btn_close
        filler = max(10, self._content_w - used - 4)
        self.window.addElement(self._spacer(filler))

        self.btn_close.onClick = self._on_close
        self.window.addElement(self.btn_close)
        self.window.addReturn()

        self.window.addSpace(8)

        # Status (two lines: summary, then anything needing attention)
        self.window.addElement(self._spacer(self._pad_l))
        self.status.fixedWidth = self._content_w
        self.status.text = "Linked 0 maps across 0 materials. Created: 0."
        self.window.addElement(self.status)
        self.window.addReturn()

        self.window.addElement(self._spacer(self._pad_l))
        self.status2.fixedWidth = self._content_w
        self.status2.text = ""
        self.window.addElement(self.status2)
        self.window.addReturn()

        self.window.addSpace(6)

        # Issues. Fixed pool of labels, filled in after Preview/Apply - the
        # layout itself is never rebuilt.
        self.window.addElement(self._spacer(self._pad_l))
        self.window.addElement(self._divider(self._divider_w))
        self.window.addReturn()

        self.window.addElement(self._spacer(self._pad_l))
        lbl_iss = mset.UILabel()
        lbl_iss.text = "Issues:"
        lbl_iss.fixedWidth = self._content_w
        self.window.addElement(lbl_iss)
        self.window.addReturn()

        for i, lbl in enumerate(self._report_labels):
            self.window.addElement(self._spacer(self._pad_l + 6))
            lbl.fixedWidth = self._content_w - 6
            lbl.text = "Press “Preview matches” to check." if i == 0 else ""
            self.window.addElement(lbl)
            self.window.addReturn()

        self.window.addSpace(8)

        # Footer bottom-right
        self.window.addElement(self._spacer(self._pad_l))
        footer_w = 210
        footer_pad = max(0, self._content_w - footer_w)
        self.window.addElement(self._spacer(footer_pad))
        footer = mset.UILabel()
        footer.text = FOOTER_TEXT
        footer.fixedWidth = footer_w
        self.window.addElement(footer)
        self.window.addReturn()

        self.window.visible = True


def show_window():
    global _WINDOW_SINGLETON
    try:
        if _WINDOW_SINGLETON is not None:
            try:
                _WINDOW_SINGLETON.window.close()
            except Exception:
                pass
    except Exception:
        pass

    log(f"Loaded {PLUGIN_TITLE}")
    _WINDOW_SINGLETON = TexturesToMaterialsWindow()
